"""Indicadores y senales. Todo se calcula con datos hasta el dia t (nunca mira el futuro),
asi que la misma funcion sirve para hoy y para reconstruir el pasado."""
import numpy as np
import pandas as pd

import config


def rsi(c: pd.DataFrame, n=14) -> pd.DataFrame:
    d = c.diff()
    sube = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    baja = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return 100 - 100 / (1 + sube / baja.replace(0, np.nan))


def indicadores(p) -> dict:
    c, v = p.cierre, p.volumen
    r = c.pct_change(fill_method=None)
    ret = lambda k: (c / c.shift(k) - 1) * 100
    vprev20 = v.shift(1).rolling(20, min_periods=15).mean()
    return {
        "r1d": r * 100,
        "r1s": ret(5), "r1m": ret(21), "r3m": ret(63), "r12": ret(252),
        "mom": (c.shift(21) / c.shift(252) - 1) * 100,       # 12 meses sin el ultimo
        "vol20": r.rolling(20, min_periods=15).std() * np.sqrt(252) * 100,
        "vol90": r.rolling(90, min_periods=60).std() * np.sqrt(252) * 100,
        "liq": (c * v * p.a_usd).rolling(20, min_periods=10).mean() / 1e6,
        "rsi": rsi(c),
        "dist52": (c / c.rolling(252, min_periods=200).max() - 1) * 100,
        "sobre_ma200": c > c.rolling(200, min_periods=180).mean(),
        "ma200": c.rolling(200, min_periods=180).mean(),
        "volx": v / vprev20,
        "volx5": v.rolling(5, min_periods=4).mean() / v.shift(5).rolling(20, min_periods=15).mean(),
        # volumen de la ultima semana vs las 10 semanas anteriores (Gervais, Kaniel y Mingelgrin)
        "volsem": v.rolling(5, min_periods=4).mean() / v.shift(5).rolling(50, min_periods=40).mean(),
        **relativos(p),
    }


def relativos(p):
    """Contra el mercado (SPY), en dolares: diferencia de retorno a 5 y 21 dias y correlacion de
    60 dias de los retornos diarios. Como en la Mesa (relS, relM, corr)."""
    usd = p.cierre * p.a_usd
    bm = config.BENCHMARK
    if bm not in usd:
        return {}
    r = usd.pct_change(fill_method=None)
    ret = lambda k: (usd / usd.shift(k) - 1) * 100
    spy5, spy21 = ret(5)[bm], ret(21)[bm]
    return {"relS": ret(5).sub(spy5, axis=0), "relM": ret(21).sub(spy21, axis=0),
            "corr": r.rolling(60, min_periods=40).corr(r[bm])}


def candidatos(f: dict, acciones: list) -> dict:
    """Para cada tipo de senal: tabla fecha x ticker con el puntaje (NaN = no califica)."""
    g = {k: x[acciones] for k, x in f.items()}
    liq = g["liq"] >= config.LIQ_MIN_USD_MM
    out = {}

    # Recomendacion: momentum 12-1 + cerca del maximo de 52 semanas + volumen semanal alto.
    # Fuera: bajo su promedio de 200 dias, o recalentadas (reversion de corto plazo).
    liq_rec = g["liq"] >= config.LIQ_MIN_RECOMENDACION
    # congelada = probable compra/fusion en efectivo pendiente: el precio ya no se mueve (ver config)
    viva = ~(g["vol20"] < config.VOL_MIN_CONGELADA)
    ok = (liq_rec & g["sobre_ma200"] & (g["mom"] > 0) & (g["dist52"] >= -15)
          & ~(g["r1s"] >= 10) & ~(g["rsi"] >= 80) & viva)
    rk = lambda x: x.where(ok).rank(axis=1, pct=True)
    w = config.PESOS_RECOMENDACION
    rmom = rk(g["mom"])
    sc = (w["momentum_12_1"] * rmom + w["cerca_maximo_52s"] * rk(g["dist52"])
          + w["volumen_semanal"] * rk(g["volsem"].clip(upper=5)))
    japon = [c for c in sc.columns if c.endswith(".T")]
    sc[japon] = sc[japon] * config.CASTIGO_JAPON
    out["recomendada"] = sc.where(ok & (rmom >= 0.7))
    out["lista"] = out["recomendada"]

    # Grandes y liquidas: misma regla, rankeada solo entre las que transan >= LIQ_MIN_GRANDES al dia
    okg = ok & (g["liq"] >= config.LIQ_MIN_GRANDES)
    rkg = lambda x: x.where(okg).rank(axis=1, pct=True)
    rmg = rkg(g["mom"])
    scg = (w["momentum_12_1"] * rmg + w["cerca_maximo_52s"] * rkg(g["dist52"])
           + w["volumen_semanal"] * rkg(g["volsem"].clip(upper=5)))
    scg[japon] = scg[japon] * config.CASTIGO_JAPON
    out["grandes"] = scg.where(okg & (rmg >= 0.7))

    # Corto plazo: ola de la semana + tendencia ya formada + liquidez + no recalentada
    rk_all = g["mom"].rank(axis=1, pct=True)
    ok_c = ((g["liq"] >= config.CORTO_LIQ_MIN) & g["sobre_ma200"] & (rk_all >= 0.5)
            & (g["r1s"] >= 8) & (g["volx5"] >= 1.3) & (g["r1d"] >= -2) & (g["rsi"] < config.CORTO_RSI_MAX))
    out["corto"] = (g["r1s"] * g["volx5"].clip(upper=4) ** 0.5 + 10 * rk_all).where(ok_c)
    out["mercado"] = sc.where(ok & (rmom >= 0.7))

    ok = liq & (g["r1d"] >= 3) & (g["volx"] >= 1.5)
    out["ola_hoy"] = (g["r1d"] * g["volx"].clip(upper=6) ** 0.5 + 0.2 * g["r1s"]).where(ok)

    ok = liq & (g["r1s"] >= 8) & (g["volx5"] >= 1.3) & (g["r1d"] >= -2)
    out["ola_semana"] = (g["r1s"] * g["volx5"].clip(upper=4) ** 0.5).where(ok)

    pts = ((g["dist52"] >= -8).astype(float) + 0.5 * (g["dist52"] >= -3)
           + (g["volx5"] >= 1.3) + ((g["volx"] >= 1.5) & (g["r1d"] > 0) & (g["r1d"] < 3))
           + ((g["r1m"] > 0) & (g["r3m"] > 0))
           + 0.5 * ((g["rsi"] >= 50) & (g["rsi"] <= 68)) - 1.0 * (g["rsi"] >= 75)
           + 0.5 * (g["vol20"] < 0.75 * g["vol90"]))
    if "corr" in g:   # como en la Mesa: va por su cuenta (+0,5), se mueve como el indice (-0,5)
        pts = pts + 0.5 * (g["corr"] < 0.3) - 0.5 * (g["corr"] >= 0.6)
    if "relS" in g:   # peor que el mercado esta semana Y este mes: fuera (veto relativo de la Mesa)
        pts = pts.where(~((g["relS"] <= 0) & (g["relM"] <= 0)), -9)
    ok = liq & (g["r1d"] < 3) & (g["r1s"] < 8) & (pts >= 3) & g["dist52"].notna()
    out["pre_ola"] = (pts + g["volx5"].clip(upper=3) / 10).where(ok)

    ok = liq & g["sobre_ma200"] & (g["r1m"] > -5)
    rango = g["mom"].where(ok).rank(axis=1, pct=True)
    out["tendencia"] = g["mom"].where(ok & (rango >= 0.95))
    return out


def lista_del_dia(tabla: pd.DataFrame, d, grupos=None, n=None) -> list:
    """Las n mejores del dia, maximo MAX_POR_GRUPO por sector o pais. Misma funcion para la pagina,
    el registro y la reconstruccion hacia atras."""
    n = n or config.MAX_POR_DIA["recomendada"]
    fila = tabla.loc[d].dropna().sort_values(ascending=False)
    lista, por_grupo = [], {}
    for tk, sc in fila.items():
        gr = (grupos or {}).get(tk, tk)
        if por_grupo.get(gr, 0) >= config.MAX_POR_GRUPO:
            continue
        por_grupo[gr] = por_grupo.get(gr, 0) + 1
        lista.append((tk, float(sc)))
        if len(lista) >= n:
            break
    return lista


def por_mercado_del_dia(tabla: pd.DataFrame, d, mercados: dict, n=None) -> dict:
    """Las n mejores de cada mercado ese dia."""
    n = n or config.MAX_POR_DIA["mercado"]
    fila = tabla.loc[d].dropna().sort_values(ascending=False)
    out = {}
    for tk, sc in fila.items():
        mk = mercados.get(tk)
        if mk is None or len(out.setdefault(mk, [])) >= n:
            continue
        out[mk].append((tk, float(sc)))
    return out


def elegir(cand: dict, fechas_nuevas, previas: pd.DataFrame, cal, grupos=None, mercados=None) -> list:
    """Recorre las fechas nuevas en orden y elige las mejores de cada tipo, sin repetir una
    accion que ya se senalo hace menos de ENFRIAMIENTO dias (contando las ya registradas)."""
    pos = {d: i for i, d in enumerate(cal)}
    ultimo = {}
    if previas is not None and len(previas):
        for fe, tk, tp in previas[["fecha", "ticker", "tipo"]].itertuples(index=False):
            i = pos.get(pd.Timestamp(fe))
            if i is not None:
                ultimo[(tp, tk)] = max(ultimo.get((tp, tk), -10**9), i)
    # "recomendada" registra solo las que ENTRAN a la lista: hay que saber el ultimo dia que cada
    # accion estuvo en la lista (no solo el dia que se registro). Se reconstruye recalculando las
    # listas de los dias anteriores, asi la corrida diaria y la reconstruccion hacia atras coinciden.
    if "recomendada" in cand and len(fechas_nuevas):
        i0 = pos[fechas_nuevas[0]]
        for j in range(max(0, i0 - config.ENFRIAMIENTO["recomendada"] - 1), i0):
            for tk, _ in lista_del_dia(cand["recomendada"], cal[j], grupos):
                ultimo[("recomendada", tk)] = max(ultimo.get(("recomendada", tk), -10**9), j)
    elegidas = []
    for d in fechas_nuevas:
        i = pos[d]
        for tipo, tabla in cand.items():
            if tipo == "mercado":
                for lista in por_mercado_del_dia(tabla, d, mercados or {}).values():
                    for tk, sc in lista:
                        elegidas.append({"fecha": d, "ticker": tk, "tipo": tipo, "puntaje": round(sc, 3)})
                continue
            if tipo in ("recomendada", "lista", "grandes", "chile"):
                # "lista": se registran las 10 del dia, todas. "recomendada": solo las que entran
                # (no estuvieron en la lista en los ultimos ENFRIAMIENTO dias). No se rellena con
                # otras mas abajo: lo registrado es exactamente lo que la pagina recomendo.
                for tk, sc in lista_del_dia(tabla, d, grupos):
                    if i - ultimo.get((tipo, tk), -10**9) >= config.ENFRIAMIENTO[tipo]:
                        elegidas.append({"fecha": d, "ticker": tk, "tipo": tipo, "puntaje": round(float(sc), 3)})
                    ultimo[(tipo, tk)] = i      # mientras siga en la lista, no se vuelve a registrar
                continue
            fila = tabla.loc[d].dropna().sort_values(ascending=False)
            n = 0
            for tk, sc in fila.items():
                if i - ultimo.get((tipo, tk), -10**9) < config.ENFRIAMIENTO[tipo]:
                    continue
                elegidas.append({"fecha": d, "ticker": tk, "tipo": tipo, "puntaje": round(float(sc), 3)})
                ultimo[(tipo, tk)] = i
                n += 1
                if n >= config.MAX_POR_DIA[tipo]:
                    break
    return elegidas


def candidatos_chile(f: dict, chile: list) -> pd.DataFrame:
    """Regla de la recomendacion, rankeada solo entre acciones chilenas (bolsa chica: liquidez minima menor)."""
    w = config.PESOS_RECOMENDACION
    g = {k: f[k][chile] for k in ("liq", "sobre_ma200", "mom", "dist52", "r1s", "rsi", "volsem", "vol20")}
    ok = ((g["liq"] >= config.LIQ_MIN_CHILE) & g["sobre_ma200"] & (g["mom"] > 0) & (g["dist52"] >= -15)
          & ~(g["r1s"] >= 10) & ~(g["rsi"] >= 80) & ~(g["vol20"] < config.VOL_MIN_CONGELADA))
    rk = lambda x: x.where(ok).rank(axis=1, pct=True)
    rm = rk(g["mom"])
    sc = (w["momentum_12_1"] * rm + w["cerca_maximo_52s"] * rk(g["dist52"])
          + w["volumen_semanal"] * rk(g["volsem"].clip(upper=5)))
    return sc.where(ok & (rm >= 0.5))
