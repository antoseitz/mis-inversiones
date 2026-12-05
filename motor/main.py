"""Corrida diaria.  python -m motor.main            (datos reales de Yahoo)
                   python -m motor.main --sintetico (datos falsos, para probar sin internet)
"""
import json
import math
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd

import config
from motor import datos, registro, senales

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


def guardar(nombre, obj):
    SALIDA.mkdir(parents=True, exist_ok=True)
    (SALIDA / nombre).write_text(json.dumps(limpiar(obj), ensure_ascii=False, indent=1), encoding="utf-8")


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
                      "dist52": f["dist52"][t.ticker].iloc[-1] / 100})
    return sorted(filas, key=lambda r: -(r["r3m"] if np.isfinite(r["r3m"]) else -9))


def main():
    global SALIDA
    sint = "--sintetico" in sys.argv
    if sint:   # la prueba escribe en prueba/ (ignorada por git) para no ensuciar el registro real
        prueba = RAIZ / "prueba"
        registro.F_SENALES, registro.F_RESULT = prueba / "senales.csv", prueba / "resultados.csv"
        SALIDA = prueba / "datos"
        for f_ in ((registro.F_SENALES, registro.F_RESULT) if "--seguir" not in sys.argv else ()):
            f_.unlink(missing_ok=True)
    instr = pd.read_csv(RAIZ / "universo" / "instrumentos.csv")
    p = datos.sintetico(instr) if sint else datos.descargar(instr, config.PERIODO_DESCARGA, config.BENCHMARK)
    if not sint:
        p = quitar_dia_incompleto(p)
        datos.validar(p, instr)
    cal = p.cierre.index
    info = instr.set_index("ticker")
    activo = info["activo"] if "activo" in info else pd.Series(1, index=info.index)
    acciones = [t for t in p.cierre.columns if info.loc[t, "tipo"] == "accion" and activo[t] == 1]
    print(f"{len(p.cierre.columns)} instrumentos con datos, {len(cal)} dias "
          f"({cal[0].date()} a {cal[-1].date()}), USD/CLP {p.usdclp.iloc[-1]:.1f}")

    f = senales.indicadores(p)
    cand = senales.candidatos(f, acciones)

    # ---- 1. senales nuevas ----
    prev = registro.leer(registro.F_SENALES, registro.COLS_SENAL)
    desde = max(CALENTAMIENTO, len(cal) - config.DIAS_RETRO_MAX)
    if len(prev):
        ult = pd.Timestamp(prev["fecha"].max())
        nuevas_f = [d for d in cal[desde:] if d > ult]
    else:
        nuevas_f = list(cal[desde:])
    elegidas = pd.DataFrame(senales.elegir(cand, nuevas_f, prev, cal))
    if len(elegidas):
        primera_vez = len(prev) == 0
        e = elegidas
        e["id"] = e["fecha"].dt.strftime("%Y-%m-%d") + "|" + e["ticker"] + "|" + e["tipo"]
        e["nombre"] = e["ticker"].map(info["nombre"])
        e["moneda"] = e["ticker"].map(info["moneda"])
        e["cierre_local"] = [p.cierre.at[d, t] for d, t in zip(e["fecha"], e["ticker"])]
        e["cierre_clp"] = [p.cierre.at[d, t] * p.a_clp.at[d, t] for d, t in zip(e["fecha"], e["ticker"])]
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
        e["origen"] = np.where(e["fecha"] < cal[-1], "retro" if primera_vez else "tardia",
                               np.where(a_tiempo, "vivo", "tardia"))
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
    marc = registro.marcador(todas, res)
    hoy = cal[-1]
    hoy_s = todas[todas["fecha"] == hoy.strftime("%Y-%m-%d")]
    lista = []
    for s in hoy_s.itertuples(index=False):
        t = s.ticker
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
        "sintetico": sint, "usdclp": p.usdclp.iloc[-1],
        "usdclp_r1m": p.usdclp.iloc[-1] / p.usdclp.iloc[-22] - 1,
        "spy_clp_r1m": spy_clp.iloc[-1] / spy_clp.iloc[-22] - 1,
        "costos": config.COSTO_POR_LADO,
        "nombres": config.NOMBRES_SENAL, "descripciones": config.DESCRIPCION_SENAL,
        "senales": sorted(lista, key=lambda r: (list(config.NOMBRES_SENAL).index(r["tipo"]), -r["puntaje"])),
        "mercados": mapa_mercados(p, instr, f),
    })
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
