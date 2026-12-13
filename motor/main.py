"""Corrida diaria.  python -m motor.main            (datos reales de Yahoo)
                   python -m motor.main --sintetico (datos falsos, para probar sin internet)
"""
import json
import re
from pathlib import Path
import math
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import config
from motor import olas, resultados, datos, dolar, fundamentales, modelos, redes, registro, senales

GARCH = pd.DataFrame()      # volatilidad pronosticada por GARCH(1,1), por instrumento


def vol_pron(t, f, hoy):
    """Volatilidad anual esperada para los proximos ~3 meses: GARCH si convergio, si no la de 90 dias."""
    if t in GARCH.index and np.isfinite(GARCH.at[t, "vol_3m"]):
        return float(GARCH.at[t, "vol_3m"])
    v = f["vol90"].at[hoy, t] / 100
    return float(v) if np.isfinite(v) else None

RAIZ = registro.RAIZ
SALIDA = RAIZ / "docs" / "datos"
CALENTAMIENTO = 260          # dias de historia necesarios antes de la primera senal


def limpiar(x):
    """Pasa numpy/pandas a tipos JSON y NaN a null."""
    if isinstance(x, dict):
        return {str(k): limpiar(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [limpiar(v) for v in x]
    if isinstance(x, (np.bool_, bool)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return None if not math.isfinite(float(x)) else round(float(x), 6)
    if isinstance(x, pd.Timestamp):
        return x.strftime("%Y-%m-%d")
    return x


COBERTURA_RES = 0.0
PROX_RES = {}      # proximas publicaciones de resultados: {ticker: {dia, mov, sube, n, ultimo}}


def guardar(nombre, obj, compacto=False):
    SALIDA.mkdir(parents=True, exist_ok=True)
    txt = (json.dumps(limpiar(obj), ensure_ascii=False, separators=(",", ":")) if compacto
           else json.dumps(limpiar(obj), ensure_ascii=False, indent=1))
    (SALIDA / nombre).write_text(txt, encoding="utf-8")


def quitar_dia_incompleto(p):
    """Si se corre a mano con la bolsa de EE.UU. abierta, el ultimo dia es parcial: se descarta."""
    ahora = datetime.now(timezone.utc)
    ult = p.cierre.index[-1]
    if ult.date() == ahora.date() and ahora.hour < 21:
        print(f"  {ult.date()} todavia no cierra: se ignora ese dia")
        for campo in ("apertura", "cierre", "volumen", "a_clp", "a_usd"):
            setattr(p, campo, getattr(p, campo).iloc[:-1])
        p.usdclp = p.usdclp.iloc[:-1]
    return p


def mapa_mercados(p, instr, f):
    """Tabla simple de ETFs de paises y sectores, en pesos."""
    etfs = instr[(instr["tipo"] == "etf") & instr["ticker"].isin(p.cierre.columns)]
    clp = p.cierre[etfs["ticker"]] * p.a_clp[etfs["ticker"]]
    ret = lambda k: (clp.iloc[-1] / clp.iloc[-1 - k] - 1) if len(clp) > k else np.nan
    filas = []
    for t in etfs.itertuples(index=False):
        filas.append({"ticker": t.ticker, "nombre": t.nombre, "region": t.region,
                      "r1m": ret(21)[t.ticker], "r3m": ret(63)[t.ticker], "r12": ret(252)[t.ticker],
                      "vol": f["vol20"][t.ticker].iloc[-1] / 100,
                      "sobre_ma200": bool(f["sobre_ma200"][t.ticker].iloc[-1]),
                      "dist52": f["dist52"][t.ticker].iloc[-1] / 100,
                      "vol_3m": GARCH.at[t.ticker, "vol_3m"] if t.ticker in GARCH.index else None,
                      "vol_larga": GARCH.at[t.ticker, "vol_larga"] if t.ticker in GARCH.index else None})
    return sorted(filas, key=lambda r: -(r["r3m"] if np.isfinite(r["r3m"]) else -9))


def quitar_no_xtb(donde):
    """universo/no_xtb.txt: acciones que se buscaron en XTB y no estan. Se les quita "XTB" de donde
    comprar; si tampoco estan en Fintual quedan solo para mirar (sin senales ni recomendacion)."""
    arch = Path(__file__).resolve().parent.parent / "universo" / "no_xtb.txt"
    if not arch.exists():
        return donde
    no = {l.split("#")[0].strip().upper() for l in arch.read_text(encoding="utf-8").splitlines()} - {""}
    d = donde.fillna("").astype(str).copy()
    for t in d.index:
        if t.upper() in no:
            d[t] = "|".join(x for x in d[t].split("|") if x and not x.startswith("XTB"))
    print(f"no_xtb.txt: {len(no)} acciones marcadas")
    return d


def completar_rsi(todas, f):
    t = todas.copy()
    # distancia al maximo del año el dia de la senal (para medir si conviene comprar cerca del maximo)
    fechas = pd.to_datetime(t["fecha"])
    d52 = f["dist52"]
    t["dist52"] = [d52.at[d, k] if (k in d52.columns and d in d52.index) else np.nan for d, k in zip(fechas, t["ticker"])]
    if "rsi" not in t:
        t["rsi"] = np.nan
    t["rsi"] = pd.to_numeric(t["rsi"], errors="coerce")
    falta = t["rsi"].isna()
    if falta.any():
        rs = f["rsi"]
        fechas = pd.to_datetime(t.loc[falta, "fecha"])
        t.loc[falta, "rsi"] = [rs.at[d, k] if (k in rs.columns and d in rs.index) else np.nan
                               for d, k in zip(fechas, t.loc[falta, "ticker"])]
    return t


def pesos_por_vol(filas):
    """Cuanto poner en cada una: menos en las mas volatiles (peso ~ 1/volatilidad), tope PESO_MAXIMO."""
    inv = np.array([1 / x["vol"] if x.get("vol") and x["vol"] > 0 else 0 for x in filas])
    if inv.sum() <= 0:
        return
    w = inv / inv.sum()
    for _ in range(10):
        w = np.minimum(w, config.PESO_MAXIMO)
        w = w / w.sum()
    for x, wi in zip(filas, w):
        x["peso"] = float(wi)


def estado_accion(t, f, hoy, rango_mom):
    """La regla para lo que ya tienes: mantener mientras siga sobre su promedio de 200 dias y su
    momentum no caiga al 35% mas bajo. Sin datos suficientes: 'sin datos' (nunca 'vender' por defecto)."""
    if t not in f["ma200"] or not np.isfinite(f["ma200"].at[hoy, t]) or not np.isfinite(rango_mom.get(t, np.nan)):
        return "sin datos"
    if not bool(f["sobre_ma200"].at[hoy, t]) or rango_mom[t] < config.UMBRAL_VENTA_MOMENTUM:
        return "considerar vender"
    if f["vol20"].at[hoy, t] < config.VOL_MIN_CONGELADA:
        return "precio congelado"
    return "mantener"


def rango_momentum(f, info):
    """Percentil del momentum 12-1 entre TODAS las acciones (tambien las que salieron del indice)."""
    todas = [t for t in f["mom"].columns if info.loc[t, "tipo"] == "accion"]
    return f["mom"][todas].iloc[-1].rank(pct=True)


def estado_universo(p, f, info, acciones, lista_hoy):
    """Datos compactos de cada instrumento, para la pestaña 'Mi cartera' (calculada en el navegador)."""
    hoy = p.cierre.index[-1]
    rango_mom = rango_momentum(f, info)
    en_lista = {x["ticker"] for x in lista_hoy}
    out = {}
    for t in p.cierre.columns:
        c = p.cierre.at[hoy, t]
        if not np.isfinite(c):
            continue
        sector = info.loc[t, "sector"] if isinstance(info.loc[t, "sector"], str) else ""
        r4 = lambda x, k=4: round(float(x), k) if x is not None and np.isfinite(x) else None
        dn = info.loc[t, "donde"]
        out[t] = {"n": info.loc[t, "nombre"], "m": info.loc[t, "moneda"], "d": float(info.loc[t, "divisor"]),
                  "w": dn if isinstance(dn, str) else "", "k": info.loc[t, "tipo"],
                  "mk": registro.mercado(t, sector), "px": r4(c / float(info.loc[t, "divisor"]), 4),
                  "clp": r4(c * p.a_clp.at[hoy, t], 2),
                  "e": estado_accion(t, f, hoy, rango_mom) if info.loc[t, "tipo"] == "accion" else None,
                  "rm": r4(rango_mom.get(t), 3), "ma": bool(f["sobre_ma200"].at[hoy, t]),
                  "l": t in en_lista,
                  # para la pestaña Explorar (todas las acciones del mundo)
                  "s": sector, "r": info.loc[t, "region"] if isinstance(info.loc[t, "region"], str) else "",
                  "d1": r4(f["r1d"].at[hoy, t] / 100), "d5": r4(f["r1s"].at[hoy, t] / 100),
                  "m1": r4(f["r1m"].at[hoy, t] / 100), "y1": r4(f["r12"].at[hoy, t] / 100),
                  "mo": r4(f["mom"].at[hoy, t] / 100), "rs": r4(f["rsi"].at[hoy, t], 1),
                  "vx": r4(f["volx"].at[hoy, t], 2), "dm": r4(f["dist52"].at[hoy, t] / 100),
                  "lq": r4(f["liq"].at[hoy, t], 2)}
        if f["vol20"].at[hoy, t] < config.VOL_MIN_CONGELADA:
            out[t]["cg"] = 1    # precio congelado: probable compra en efectivo pendiente
    return out


def seleccion_hoy(cand, p, f, info, grupos, lista=None):
    """Lo que la regla elegiria con el cierre de HOY: para empezar a invertir ya, sin esperar al mes."""
    hoy = p.cierre.index[-1]
    elegidas = []
    for t, sc in (lista if lista is not None else senales.lista_del_dia(cand["recomendada"], hoy, grupos)):
        div = float(info.loc[t, "divisor"])
        sector = info.loc[t, "sector"] if isinstance(info.loc[t, "sector"], str) else ""
        elegidas.append({
            "ticker": t, "nombre": info.loc[t, "nombre"], "puntaje": float(sc),
            "mercado": registro.mercado(t, sector), "sector": sector, "region": info.loc[t, "region"],
            "donde": str(info.loc[t, "donde"]).split("|"), "moneda": info.loc[t, "moneda"], "divisor": div,
            "precio": p.cierre.at[hoy, t] / div, "precio_clp": p.cierre.at[hoy, t] * p.a_clp.at[hoy, t],
            "mom": f["mom"].at[hoy, t] / 100, "dist52": f["dist52"].at[hoy, t] / 100,
            "volsem": f["volsem"].at[hoy, t], "vol": vol_pron(t, f, hoy),
            "rango_3m": (vol_pron(t, f, hoy) or 0) * np.sqrt(60 / 252),
            "r1s": f["r1s"].at[hoy, t] / 100,
            "rsi": f["rsi"].at[hoy, t], "volx": f["volx"].at[hoy, t],
            # promedio de 200 dias en la moneda del precio mostrado: para avisar en vivo si hoy cae bajo el
            "ma200": f["ma200"].at[hoy, t] / div if "ma200" in f else None,
            # volumen diario promedio (20 dias), para comparar en vivo el volumen de hoy
            "vol_prom": float(p.volumen[t].iloc[-21:-1].mean()) if t in p.volumen else None,
        })
    pesos_por_vol(elegidas)
    return elegidas


def armar_cartera(todas, p, f, info, acciones, marc):
    """La recomendacion del mes vigente y el estado de las de los ultimos ~3 meses."""
    cal, hoy = p.cierre.index, p.cierre.index[-1]
    rec = todas[todas["tipo"] == "recomendada"]
    bm = config.BENCHMARK
    spy = p.cierre[bm]
    ma200 = spy.rolling(200).mean().iloc[-1]
    regimen = {"spy_sobre_ma200": bool(spy.iloc[-1] > ma200),
               "spy_r12": spy.iloc[-1] / spy.iloc[-253] - 1 if len(spy) > 253 else None}
    if rec.empty:
        return {"fecha": None, "acciones": [], "anteriores": [], "regimen": regimen}
    pos = {d.strftime("%Y-%m-%d"): i for i, d in enumerate(cal)}
    rango_mom = rango_momentum(f, info)
    h = config.PLAZO["recomendada"]

    def fila(s):
        t = s.ticker
        i0 = pos.get(s.fecha, len(cal) - 1)
        dias = len(cal) - 1 - i0
        ahora_clp = p.cierre.at[hoy, t] * p.a_clp.at[hoy, t] if t in p.cierre else np.nan
        # referencia con el precio AJUSTADO de ese dia (si hubo split, el guardado ya no sirve)
        fe = pd.Timestamp(s.fecha)
        ref = (p.cierre.at[fe, t] * p.a_clp.at[fe, t]) if (t in p.cierre and fe in p.cierre.index) else s.cierre_clp
        ref = ref if np.isfinite(ref) and ref > 0 else s.cierre_clp
        estado = "plazo cumplido: revisar" if dias >= h else estado_accion(t, f, hoy, rango_mom)
        return {"ticker": t, "nombre": s.nombre, "fecha": s.fecha, "dias": dias,
                "mercado": registro.mercado(t, info.loc[t, "sector"] if isinstance(info.loc[t, "sector"], str) else ""),
                "sector": info.loc[t, "sector"] if isinstance(info.loc[t, "sector"], str) else "",
                "region": info.loc[t, "region"], "donde": str(info.loc[t, "donde"]).split("|"),
                "moneda": s.moneda, "divisor": float(info.loc[t, "divisor"]),
                "precio": s.cierre_local / float(info.loc[t, "divisor"]), "precio_clp": ref,
                "desde_senal_clp": ahora_clp / ref - 1 if ref else None,
                "estado": estado, "puntaje": s.puntaje,
                "mom": f["mom"].at[hoy, t] / 100 if t in p.cierre else None,
                "dist52": f["dist52"].at[hoy, t] / 100 if t in p.cierre else None,
                "volsem": f["volsem"].at[hoy, t] if t in p.cierre else None,
                "vol": vol_pron(t, f, hoy) if t in p.cierre else None}

    ultima = rec["fecha"].max()
    actual = [fila(s) for s in rec[rec["fecha"] == ultima].itertuples(index=False)]
    pesos_por_vol(actual)
    i_ult = pos.get(ultima, len(cal) - 1)
    previas = rec[(rec["fecha"] < ultima) & rec["fecha"].map(lambda d: len(cal) - 1 - pos.get(d, 0) <= h + 5)]
    previas = previas.sort_values("fecha").drop_duplicates("ticker", keep="last").sort_values("fecha", ascending=False)
    st = marc["tipos"].get("recomendada", {}).get(str(h), {})
    return {"fecha": ultima, "dias_desde": len(cal) - 1 - i_ult, "acciones": actual,
            "anteriores": [fila(s) for s in previas.itertuples(index=False)],
            "regimen": regimen, "plazo": h,
            "evidencia": {"todas": st.get("todas", {}), "vivo": st.get("vivo", {}),
                          "veredicto": marc["veredicto"].get("recomendada", {}),
                          "por_mercado": marc["por_mercado"].get("recomendada", {}),
                          "por_rsi": marc["por_rsi"].get("recomendada", {}),
                          "por_dist52": marc["por_dist52"].get("recomendada", {})},
            "evidencia_lista": {"todas": marc["tipos"].get("lista", {}).get(str(h), {}).get("todas", {}),
                                "vivo": marc["tipos"].get("lista", {}).get(str(h), {}).get("vivo", {}),
                                "veredicto": marc["veredicto"].get("lista", {}),
                                "por_mercado": marc["por_mercado"].get("lista", {}),
                                "por_rsi": marc["por_rsi"].get("lista", {}),
                                "por_dist52": marc["por_dist52"].get("lista", {})}}


ETF_MERCADO = {"EE.UU.": "SPY", "Europa": "VGK", "Japón": "EWJ", "Corea": "EWY", "Taiwán": "EWT",
               "Hong Kong": "FXI", "India": "INDA", "Asia (ADR en Nueva York)": "VWO"}


def estado_mercados(cartera, mercados_tabla, uni, marc):
    """Veredicto simple por mercado, con reglas fijas (tendencia del mercado completo = 'time-series
    momentum', Moskowitz, Ooi y Pedersen 2012) y sus razones en palabras."""
    filas = {m["ticker"]: m for m in mercados_tabla}
    pm = marc["por_mercado"].get("mercado", {})
    out = {}
    for mk in cartera.get("por_mercado", {}):
        etf = filas.get(ETF_MERCADO.get(mk, ""), {})
        acc = [u for u in uni.values() if u["k"] == "accion" and u["mk"] == mk and u["e"] in ("mantener", "considerar vender")]
        amplitud = sum(u["e"] == "mantener" for u in acc) / len(acc) if acc else None
        pts, razones = 0, []
        if etf:
            if etf.get("sobre_ma200"):
                pts += 1; razones.append(f"el mercado ({etf['nombre']}) está sobre su promedio de 200 días: tendencia al alza")
            else:
                razones.append(f"el mercado ({etf['nombre']}) está bajo su promedio de 200 días: tendencia a la baja")
            r12 = etf.get("r12")
            if r12 is not None and np.isfinite(r12):
                if r12 > 0:
                    pts += 1
                razones.append(f"en 12 meses {'subió' if r12 > 0 else 'bajó'} {abs(r12) * 100:.0f}% medido en pesos")
            v3, vl = etf.get("vol_3m"), etf.get("vol_larga")
            if v3 and vl and np.isfinite(v3) and np.isfinite(vl):
                if v3 > 1.25 * vl:
                    pts -= 1; razones.append("está más agitado que lo normal (GARCH): más riesgo de corto plazo")
                elif v3 < 0.85 * vl:
                    razones.append("está más tranquilo que lo normal (GARCH)")
        if amplitud is not None:
            if amplitud >= 0.5:
                pts += 1
            razones.append(f"{amplitud * 100:.0f}% de sus acciones cumplen la regla (sobre su promedio y con fuerza)")
        st = pm.get(mk, {})
        dif = (st.get("media_cierre") - st.get("media_apertura")) if st.get("n") and st.get("media_cierre") is not None else None
        out[mk] = {"veredicto": "favorable" if pts >= 3 else "neutral" if pts == 2 else "desfavorable", "puntos": pts,
                   "razones": razones, "etf": etf.get("ticker"), "amplitud": amplitud,
                   "dif_cierre_vs_apertura": dif}
    return out


def calendario(dias=45):
    """Eventos importantes de los proximos dias (universo/calendario.csv, editable a mano)."""
    f = RAIZ / "universo" / "calendario.csv"
    if not f.exists():
        return []
    c = pd.read_csv(f)
    c["fecha"] = pd.to_datetime(c["fecha"])
    hoy = pd.Timestamp.today().normalize()
    c = c[(c["fecha"] >= hoy - pd.Timedelta(days=1)) & (c["fecha"] <= hoy + pd.Timedelta(days=dias))].sort_values("fecha")
    return [{"fecha": r.fecha.strftime("%Y-%m-%d"), "evento": r.evento, "alcance": r.alcance,
             "importancia": r.importancia, "nota": r.nota if isinstance(r.nota, str) else ""} for r in c.itertuples()]


def razones_preola(f, hoy, t):
    """Las razones de la pre-ola en palabras, como la Mesa."""
    g = lambda k: float(f[k].at[hoy, t]) if k in f and np.isfinite(f[k].at[hoy, t]) else None
    r = []
    d52, vx5, vx, r1d, r1m, r3m, rsi, v20, v90 = (g(k) for k in ("dist52", "volx5", "volx", "r1d", "r1m", "r3m", "rsi", "vol20", "vol90"))
    partes = []
    if d52 is not None and d52 >= -8:
        partes.append(f"a {abs(d52):.0f}% de su máximo de 52 semanas")
    if vx5 is not None and vx5 >= 1.3:
        partes.append(f"volumen de la semana {vx5:.1f}× lo normal sin haber subido fuerte (alguien está comprando)")
    if vx is not None and vx >= 1.5 and r1d is not None and 0 < r1d < 3:
        partes.append(f"hoy volumen {vx:.1f}× con precio casi quieto ({r1d:+.1f}%)")
    if r1m is not None and r3m is not None and r1m > 0 and r3m > 0:
        partes.append(f"tendencia de fondo positiva (mes {r1m:+.0f}%, 3 meses {r3m:+.0f}%)")
    if rsi is not None and 50 <= rsi <= 68:
        partes.append(f"RSI {rsi:.0f}: con fuerza y sin sobrecalentar")
    if v20 is not None and v90 is not None and v20 < 0.75 * v90:
        partes.append("volatilidad comprimida (suele preceder un movimiento)")
    if partes:
        r.append("Posible próxima ola (todavía no sube): " + "; ".join(partes))
    c = g("corr")
    if c is not None:
        if c < 0.3:
            r.append(f"Va por su cuenta (correlación {c:.2f} con el mercado): no depende de que suba todo")
        elif c >= 0.6:
            r.append(f"Se mueve casi como el índice (correlación {c:.2f})")
    rs = g("relS")
    if rs is not None and rs > 0:
        r.append(f"Le gana al mercado esta semana: {rs:+.1f}% de diferencia")
    return r


def redes_de(R, t):
    if not R:
        return None
    out = {}
    rd = (R.get("reddit") or {}).get(t)
    if rd:
        out["reddit"] = rd
        out["nivel"] = "muy comentada" if rd.get("rank", 999) <= 20 else "comentada" if rd.get("rank", 999) <= 60 else "poco"
        out["sube"] = bool(rd.get("m", 0) > 1.5 * max(rd.get("m24", 0), 1))
    if t in (R.get("stocktwits") or []):
        out["stocktwits"] = True
    for reg, lst in (R.get("yahoo") or {}).items():
        if t in lst:
            out.setdefault("yahoo", []).append(reg)
    return out or None


def correr_modelos(p, sint):
    """Dolar (VARX + GARCH/GARCH-X), contagio desde Nueva York (VARX) y correlaciones (DCC).
    Si algo falla, la pagina igual se publica: el error queda anotado."""
    out = {"errores": {}}
    try:
        local = RAIZ.parent / "dolar" / "datos" / "base_con_depuc.dta"
        out["dolar"] = dolar.correr(p, local=local if sint and local.exists() else None)
    except Exception as ex:
        import traceback
        traceback.print_exc()
        out["errores"]["dolar"] = f"{ex.__class__.__name__}: {ex}"
        out["errores"]["dolar_fuentes"] = dict(dolar.ULTIMAS_FUENTES)
    idx = None
    try:
        idx = modelos.sintetico_indices(p.cierre.index) if sint else pd.DataFrame()
        for intento in range(3):         # tras bajar 5.000 acciones Yahoo a veces corta: reintentar
            if sint or ("^GSPC" in idx and idx["^GSPC"].notna().sum() > 300):
                break
            import time
            time.sleep(30 * (intento + 1))
            try:
                idx = datos._bajar(list(modelos.INDICES), "5y", lote=20)["Close"]
            except Exception as ex:
                print(f"  indices: {ex.__class__.__name__}")
        idx.index = pd.to_datetime(idx.index).tz_localize(None) if getattr(idx.index, "tz", None) else pd.to_datetime(idx.index)
        out["contagio"] = modelos.contagio(idx)
        out["shock"] = modelos.estudio_shock(idx["^GSPC"])
        out["contagio_fuente"] = "indices oficiales (Yahoo)"
    except Exception as ex:
        # respaldo: indices armados con el promedio de las acciones de cada bolsa que ya bajamos
        print(f"  contagio con indices fallo ({ex.__class__.__name__}); uso el promedio de las acciones de cada bolsa")
        try:
            idx2 = modelos.indices_desde_panel(p)
            out["contagio"] = modelos.contagio(idx2)
            out["shock"] = modelos.estudio_shock(idx2["^GSPC"])
            out["contagio_fuente"] = "promedio de las acciones de cada bolsa (respaldo)"
        except Exception as ex2:
            out["errores"]["contagio"] = f"{ex2.__class__.__name__}: {ex2}"
    try:
        cols = [c for c in modelos.ETF_DCC if c in p.cierre]
        out["dcc"] = modelos.dcc(p.cierre[cols])
    except Exception as ex:
        out["errores"]["dcc"] = f"{ex.__class__.__name__}: {ex}"
    for k, v in out["errores"].items():
        print(f"Modelo {k} fallo: {v}")
    return out


def main():
    global SALIDA
    sint = "--sintetico" in sys.argv
    if sint:   # la prueba escribe en prueba/ (ignorada por git) para no ensuciar el registro real
        prueba = RAIZ / "prueba"
        registro.F_SENALES, registro.F_RESULT = prueba / "senales.csv", prueba / "resultados.csv"
        dolar.F_REG = prueba / "dolar.csv"
        SALIDA = prueba / "datos"
        for f_ in ((registro.F_SENALES, registro.F_RESULT, dolar.F_REG) if "--seguir" not in sys.argv else ()):
            f_.unlink(missing_ok=True)
    instr = pd.read_csv(RAIZ / "universo" / "instrumentos.csv")
    p = datos.sintetico(instr) if sint else datos.descargar(instr, config.PERIODO_DESCARGA, config.BENCHMARK)
    if not sint:
        p = quitar_dia_incompleto(p)
        datos.validar(p, instr)
    cal = p.cierre.index
    info = instr.set_index("ticker")
    info["donde"] = quitar_no_xtb(info["donde"])
    activo = info["activo"] if "activo" in info else pd.Series(1, index=info.index)
    comprable = info["donde"].fillna("").astype(str).str.len() > 0
    # las senales y recomendaciones son solo para acciones que se pueden comprar en XTB o Fintual;
    # el resto (China continental, emergentes) igual se descarga para mirarlo en "Explorar"
    acciones = [t for t in p.cierre.columns if info.loc[t, "tipo"] == "accion" and activo[t] == 1 and comprable[t]]
    print(f"{len(p.cierre.columns)} instrumentos con datos, {len(cal)} dias "
          f"({cal[0].date()} a {cal[-1].date()}), USD/CLP {p.usdclp.iloc[-1]:.1f}")

    f = senales.indicadores(p)
    global GARCH
    try:
        GARCH = modelos.garch_vol(p.cierre)
        print(f"GARCH: {len(GARCH)} instrumentos")
    except Exception as ex:
        print(f"GARCH fallo: {ex}")
    cand = senales.candidatos(f, acciones)
    # Chile: acciones de la Bolsa de Santiago (se compran con corredora chilena, fuera de XTB/Fintual)
    chile = [t for t in p.cierre.columns if t.endswith(".SN") and info.loc[t, "tipo"] == "accion" and activo[t] == 1
             and not t.startswith("CFI") and not re.search(r"fondo|\betf\b", str(info.loc[t, "nombre"]), re.I)]
    if chile:
        cand["chile"] = senales.candidatos_chile(f, chile)
    # ola de resultados: se activa cuando hay fechas de resultados de casi todas las acciones liquidas
    global COBERTURA_RES
    try:
        liq_hoy = f["liq"].iloc[-1]
        # primero las empresas mas grandes (las que mas mueven el mercado y la gente sigue)
        objetivo = sorted([t for t in acciones if (liq_hoy.get(t) or 0) >= config.CORTO_LIQ_MIN],
                          key=lambda t: -(liq_hoy.get(t) or 0))
        tab_r = resultados.sintetico(acciones, cal) if sint else resultados.actualizar(objetivo)
        COBERTURA_RES = resultados.cobertura(tab_r, objetivo)
        PROX_RES.update(resultados.proximos(tab_r, p))
        print(f"Cobertura de fechas de resultados: {COBERTURA_RES:.0%} de {len(objetivo)}")
        if COBERTURA_RES >= resultados.COBERTURA_MIN:
            cand["ola_resultados"] = resultados.candidatos(f, acciones, tab_r)
    except Exception as ex:
        print(f"ola de resultados: no se pudo ({ex})")

    # ---- 1. senales nuevas ----
    prev = registro.leer(registro.F_SENALES, registro.COLS_SENAL)
    desde = max(CALENTAMIENTO, len(cal) - config.DIAS_RETRO_MAX)
    if len(prev):
        ult = pd.Timestamp(prev["fecha"].max())
        nuevas_f = [d for d in cal[desde:] if d > ult]
    else:
        nuevas_f = list(cal[desde:])
    grupos = {t: (info.loc[t, "sector"] if isinstance(info.loc[t, "sector"], str) and info.loc[t, "sector"]
                  and not str(info.loc[t, "sector"]).startswith("Asia") else info.loc[t, "region"])
              for t in acciones}
    mercados = {t: registro.mercado(t, info.loc[t, "sector"] if isinstance(info.loc[t, "sector"], str) else "")
                for t in acciones}
    # en Chile se limita por sector (si no hay sector, sin limite): son pocas acciones
    for t in chile:
        sec = info.loc[t, "sector"] if isinstance(info.loc[t, "sector"], str) and info.loc[t, "sector"] else t
        grupos[t] = "CL|" + sec
        mercados[t] = "Chile"
    # olas "aprendidas": se puntuan con los patrones confirmados en las olas ya cerradas (hasta ayer).
    # Solo para fechas nuevas: no se reconstruyen hacia atras (eso usaria lo aprendido con el futuro).
    try:
        if len(prev) and nuevas_f:
            A = olas.aprender(completar_rsi(prev, f), registro.leer(registro.F_RESULT, registro.COLS_RES), f, info)
            for tipo_a, base in olas.APRENDIDAS.items():
                if base in cand:
                    cand[tipo_a] = olas.puntuar(cand[base], nuevas_f, f, info, A.get(base, {}))
                    print(f"{tipo_a}: {int(cand[tipo_a].notna().sum().sum())} candidatas")
    except Exception as ex:
        print(f"olas aprendidas: no se pudo ({ex})")
    elegidas = pd.DataFrame(senales.elegir(cand, nuevas_f, prev, cal, grupos, mercados))
    elegidas["_retro"] = False
    # tipos de senal nuevos (agregados despues): se reconstruye su historia hacia atras como "retro"
    if len(prev):
        nuevos_tipos = [t for t in cand if t not in set(prev["tipo"]) and t not in olas.APRENDIDAS]
        if nuevos_tipos:
            atras = [d for d in cal[desde:] if d <= ult]
            extra = pd.DataFrame(senales.elegir({t: cand[t] for t in nuevos_tipos}, atras, prev, cal, grupos, mercados))
            if len(extra):
                extra["_retro"] = extra["fecha"] < cal[-1]
                elegidas = pd.concat([extra, elegidas], ignore_index=True)
                print(f"Historia reconstruida para {nuevos_tipos}: {len(extra)} senales")
    if len(elegidas):
        primera_vez = len(prev) == 0
        e = elegidas
        e["id"] = e["fecha"].dt.strftime("%Y-%m-%d") + "|" + e["ticker"] + "|" + e["tipo"]
        e["nombre"] = e["ticker"].map(info["nombre"])
        e["moneda"] = e["ticker"].map(info["moneda"])
        e["cierre_local"] = [p.cierre.at[d, t] for d, t in zip(e["fecha"], e["ticker"])]
        e["cierre_clp"] = [p.cierre.at[d, t] * p.a_clp.at[d, t] for d, t in zip(e["fecha"], e["ticker"])]
        e["rsi"] = [round(float(f["rsi"].at[d, t]), 1) if t in f["rsi"] and pd.notna(f["rsi"].at[d, t]) else np.nan
                    for d, t in zip(e["fecha"], e["ticker"])]
        # "vivo" = anotada antes de que abra la bolsa al dia siguiente (se pudo actuar a tiempo).
        # Las de dias atrasados (corrida fallida, feriado de Yahoo) quedan como "tardia".
        def hora_apertura(t):
            suf = registro.sufijo(t)
            if suf in config.APERTURA_UTC:
                return config.APERTURA_UTC[suf]
            return config.APERTURA_UTC_EUROPA if suf else config.APERTURA_UTC_EEUU
        manana = cal[-1] + pd.offsets.BDay(1)
        ahora = pd.Timestamp.now(tz="UTC").tz_localize(None)
        a_tiempo = np.array([sint or ahora < manana + pd.Timedelta(hours=hora_apertura(t)) for t in e["ticker"]])
        e["origen"] = np.where(e["fecha"] < cal[-1],
                               np.where(e["_retro"] | primera_vez, "retro", "tardia"),
                               np.where(a_tiempo, "vivo", "tardia"))
        e = e.sort_values(["fecha", "tipo"], kind="stable")
        e["registrado_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
        e["fecha"] = e["fecha"].dt.strftime("%Y-%m-%d")
        e = e[~e["id"].isin(set(prev["id"]))]
        registro.agregar(registro.F_SENALES, e, registro.COLS_SENAL)
        print(f"Senales nuevas: {len(e)} ({e['origen'].value_counts().to_dict()})")
    todas = registro.leer(registro.F_SENALES, registro.COLS_SENAL)

    # ---- 2. resultados de las que ya cumplieron su plazo ----
    hechos = registro.leer(registro.F_RESULT, registro.COLS_RES)
    nuevos = registro.evaluar(todas, hechos, p, instr, acciones)
    registro.agregar(registro.F_RESULT, nuevos, registro.COLS_RES)
    print(f"Resultados nuevos: {len(nuevos)}")
    res = registro.leer(registro.F_RESULT, registro.COLS_RES)

    # ---- 3. archivos para la pagina ----
    # senales anotadas antes de que se guardara el RSI: se completa en memoria (no en el registro)
    # con el RSI de ese dia, que solo depende de precios hasta ese cierre.
    todas_m = completar_rsi(todas, f)
    marc = registro.marcador(todas_m, res, instr)
    try:
        guardar("olas.json", olas.historial(todas_m, res, f, info, p=p), compacto=True)
    except Exception as e:   # el historial de olas es un extra: no debe botar la corrida
        print(f"historial de olas: no se pudo ({e})")
    cartera = armar_cartera(todas, p, f, info, acciones, marc)
    cartera["hoy"] = seleccion_hoy(cand, p, f, info, grupos)
    # reserva: las siguientes de la misma lista, para que la pagina rellene si marcas que alguna
    # no esta en tu app (no cambia lo que se registra ni se mide)
    larga = senales.lista_del_dia(cand["recomendada"], cal[-1], grupos, n=config.MAX_POR_DIA["recomendada"] + 15)
    cartera["reserva"] = seleccion_hoy(cand, p, f, info, grupos, larga[len(cartera["hoy"]):])
    # grandes y liquidas: misma regla entre las que transan >= US$100 millones al dia
    larga_g = senales.lista_del_dia(cand["grandes"], cal[-1], grupos, n=config.MAX_POR_DIA["grandes"] + 15)
    ng = config.MAX_POR_DIA["grandes"]
    cartera["grandes"] = seleccion_hoy(cand, p, f, info, grupos, larga_g[:ng])
    cartera["grandes_reserva"] = seleccion_hoy(cand, p, f, info, grupos, larga_g[ng:])
    hg = config.PLAZO["grandes"]
    cartera["evidencia_grandes"] = {"todas": marc["tipos"].get("grandes", {}).get(str(hg), {}).get("todas", {}),
                                    "vivo": marc["tipos"].get("grandes", {}).get(str(hg), {}).get("vivo", {}),
                                    "veredicto": marc["veredicto"].get("grandes", {}),
                                    "por_mercado": marc["por_mercado"].get("grandes", {}),
                                    "por_rsi": marc["por_rsi"].get("grandes", {}),
                                    "por_dist52": marc["por_dist52"].get("grandes", {})}
    # Chile
    if "chile" in cand:
        larga_cl = senales.lista_del_dia(cand["chile"], cal[-1], grupos, n=config.MAX_POR_DIA["chile"])
        cartera["chile"] = seleccion_hoy(cand, p, f, info, grupos, larga_cl)
        hc = config.PLAZO["chile"]
        cartera["evidencia_chile"] = {"todas": marc["tipos"].get("chile", {}).get(str(hc), {}).get("todas", {}),
                                      "vivo": marc["tipos"].get("chile", {}).get(str(hc), {}).get("vivo", {}),
                                      "por_rsi": marc["por_rsi"].get("chile", {}),
                                      "por_dist52": marc["por_dist52"].get("chile", {})}
    # corto plazo: las 5 mejores de hoy (misma funcion de seleccion, sin limite por grupo)
    fila_c = list(cand["corto"].loc[cal[-1]].dropna().sort_values(ascending=False).head(config.MAX_POR_DIA["corto"] + 10).items())
    cartera["corto"] = seleccion_hoy(cand, p, f, info, grupos, fila_c[:config.MAX_POR_DIA["corto"]])
    cartera["corto_reserva"] = seleccion_hoy(cand, p, f, info, grupos, fila_c[config.MAX_POR_DIA["corto"]:])
    for a in cartera["corto"]:
        a["peso"] = 1.0 / max(len(cartera["corto"]), 1)
    hc = config.PLAZO["corto"]
    cartera["evidencia_corto"] = {"todas": marc["tipos"].get("corto", {}).get(str(hc), {}).get("todas", {}),
                                  "vivo": marc["tipos"].get("corto", {}).get(str(hc), {}).get("vivo", {}),
                                  "veredicto": marc["veredicto"].get("corto", {}),
                                  "por_mercado": marc["por_mercado"].get("corto", {}),
                                  "por_rsi": marc["por_rsi"].get("corto", {})}
    nm = config.MAX_POR_DIA["mercado"]
    pm_largo = senales.por_mercado_del_dia(cand["mercado"], cal[-1], mercados, n=nm + 5)
    cartera["por_mercado"] = {mk: seleccion_hoy(cand, p, f, info, grupos, l[:nm]) for mk, l in pm_largo.items()}
    cartera["por_mercado_reserva"] = {mk: seleccion_hoy(cand, p, f, info, grupos, l[nm:]) for mk, l in pm_largo.items()}
    cartera["evidencia_mercado"] = {mk: {"todas": marc["por_mercado"].get("mercado", {}).get(mk, {})}
                                    for mk in cartera["por_mercado"]}
    cartera["fecha_hoy"] = cal[-1]
    # proximas fechas de resultados de las empresas recomendadas (la "noticia" mas predecible)
    todos = (cartera["hoy"] + cartera["reserva"] + cartera.get("chile", []) + cartera["grandes"] + cartera["grandes_reserva"] + cartera["corto"] + cartera["corto_reserva"]
             + [a for k in ("por_mercado", "por_mercado_reserva") for v in cartera[k].values() for a in v]
             + cartera.get("acciones", []) + cartera.get("anteriores", []))
    fechas_res = {} if sint else datos.proximos_resultados(sorted({a["ticker"] for a in todos}))
    for t, d in fechas_res.items():
        PROX_RES.setdefault(t, {"dia": d, "n": 0, "mov": None, "sube": 0, "ultimo": None})
    for a in todos:
        a["resultados"] = fechas_res.get(a["ticker"])
    nuevas_hoy = set(todas.loc[(todas["tipo"] == "recomendada") & (todas["fecha"] == cal[-1].strftime("%Y-%m-%d")), "ticker"])
    for x in cartera["hoy"]:
        x["nueva"] = x["ticker"] in nuevas_hoy
    cartera["estado_mercados"] = estado_mercados(cartera, mapa_mercados(p, instr, f),
                                                 estado_universo(p, f, info, acciones, cartera["hoy"]), marc)
    guardar("universo.json", {"fecha": cal[-1], "usdclp": p.usdclp.iloc[-1], "plazo": config.PLAZO["recomendada"],
                              "costo": config.COSTO_POR_LADO, "i": estado_universo(p, f, info, acciones, cartera["hoy"])},
            compacto=True)
    hoy = cal[-1]
    hoy_s = todas[todas["fecha"] == hoy.strftime("%Y-%m-%d")]
    # fundamentales de las candidatas del dia (cache semanal) y tendencias en redes
    cand_hoy = sorted(set(hoy_s["ticker"]) | {a["ticker"] for a in cartera["hoy"] + cartera["corto"] + cartera["grandes"]}
                      | {a["ticker"] for v in cartera["por_mercado"].values() for a in v})
    FUND = fundamentales.actualizar(SALIDA / "fundamentales.json", cand_hoy, sintetico=sint)
    redes_prev = fundamentales.cargar(SALIDA / "redes.json")
    REDES = redes.sintetico(list(p.cierre.columns)) if sint else redes.obtener(redes_prev)
    guardar("redes.json", REDES)
    lista = []
    for s in hoy_s.itertuples(index=False):
        t = s.ticker
        fu = FUND.get(t) or {}
        f_pts, f_raz, f_al = fundamentales.puntos(fu)
        mh = config.PLAZO[s.tipo]
        tt = marc["tipos"].get(s.tipo, {}).get(str(mh), {})
        st, sv = tt.get("todas", {}), tt.get("vivo", {})
        ver = marc["veredicto"].get(s.tipo, {})
        v = f["vol20"].at[hoy, t] / 100
        lista.append({
            "ticker": t, "nombre": s.nombre, "tipo": s.tipo, "puntaje": s.puntaje,
            "region": info.loc[t, "region"], "sector": info.loc[t, "sector"],
            "donde": info.loc[t, "donde"].split("|"), "moneda": s.moneda,
            "precio": s.cierre_local / float(info.loc[t, "divisor"]), "precio_clp": s.cierre_clp,
            "divisor": float(info.loc[t, "divisor"]),
            "r1d": f["r1d"].at[hoy, t], "r1s": f["r1s"].at[hoy, t], "r1m": f["r1m"].at[hoy, t],
            "r12": f["r12"].at[hoy, t], "volx": f["volx"].at[hoy, t], "rsi": f["rsi"].at[hoy, t],
            "dist52": f["dist52"].at[hoy, t],
            "plazo_sugerido": mh, "hist_media_neta": st.get("media_neta"),
            "hist_pct_ganadoras": st.get("pct_ganadoras"), "hist_exceso_spy": st.get("exceso_spy"),
            "hist_n": st.get("n"), "hist_periodos": st.get("periodos"), "hist_exceso_base": st.get("exceso_base"),
            "vivo_n": sv.get("n", 0), "vivo_media_neta": sv.get("media_neta"),
            "vivo_exceso_spy": sv.get("exceso_spy"), "vivo_periodos": sv.get("periodos", 0),
            "veredicto": ver,
            # pre-ola estilo Mesa: puntos tecnicos + fundamentales, razones y alertas
            "pts": (round(float(s.puntaje) + f_pts, 1) if s.tipo == "pre_ola" else None),
            "razones": razones_preola(f, hoy, t) + f_raz if s.tipo == "pre_ola" else f_raz,
            "alertas": f_al,
            "fund": {k: fu.get(k) for k in ("ventas", "utilidad", "reco", "n_analistas", "upside", "resultados")} if fu else None,
            "corr": f["corr"].at[hoy, t] if "corr" in f else None,
            "relS": f["relS"].at[hoy, t] if "relS" in f else None, "relM": f["relM"].at[hoy, t] if "relM" in f else None,
            "redes": redes_de(REDES, t),
            # movimiento "normal" (1 desviacion) en el plazo sugerido, solo por volatilidad
            "mov_tipico": v * math.sqrt(mh / 252) if np.isfinite(v) else None,
        })
    recientes = (res.merge(todas[["id", "fecha", "ticker", "nombre", "tipo", "origen"]], on="id")
                 .sort_values(["fecha_salida", "fecha"], ascending=False))
    recientes = recientes[(recientes["h"] == 20) & recientes["ret_neto"].notna()].head(60)

    bm = config.BENCHMARK
    spy_clp = p.cierre[bm] * p.a_clp[bm]
    guardar("hoy.json", {
        "fecha": hoy, "generado_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "sintetico": sint, "usdclp": p.usdclp.iloc[-1], "cobertura_resultados": COBERTURA_RES, "proximos_resultados": PROX_RES,
        "usdclp_r1m": p.usdclp.iloc[-1] / p.usdclp.iloc[-22] - 1,
        "spy_clp_r1m": spy_clp.iloc[-1] / spy_clp.iloc[-22] - 1,
        "costos": config.COSTO_POR_LADO,
        "nombres": config.NOMBRES_SENAL, "descripciones": config.DESCRIPCION_SENAL,
        "senales": sorted([x for x in lista if x["tipo"] not in ("recomendada", "lista", "mercado", "corto", "grandes")],
                          key=lambda r: (list(config.NOMBRES_SENAL).index(r["tipo"]), -r["puntaje"])),
        "calendario": calendario(),
        "cartera": cartera,
        "mercados": mapa_mercados(p, instr, f),
    })
    guardar("modelos.json", correr_modelos(p, sint))
    guardar("marcador.json", {
        "fecha": hoy, "horizontes": config.HORIZONTES, "nombres": config.NOMBRES_SENAL,
        "n_senales": len(todas), "n_vivo": int((todas["origen"] == "vivo").sum()),
        "min_periodos": config.MIN_PERIODOS,
        "desde": todas["fecha"].min() if len(todas) else None,
        **marc,
        "recientes": recientes[["fecha", "ticker", "nombre", "tipo", "origen", "fecha_salida",
                                "ret_apertura", "ret_neto", "spy", "exceso_spy"]].to_dict("records"),
    })
    print(f"Listo: {len(lista)} senales hoy ({hoy.date()}).")


if __name__ == "__main__":
    main()
