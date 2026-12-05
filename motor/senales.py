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
        "volx": v / vprev20,
        "volx5": v.rolling(5, min_periods=4).mean() / v.shift(5).rolling(20, min_periods=15).mean(),
    }


def candidatos(f: dict, acciones: list) -> dict:
    """Para cada tipo de senal: tabla fecha x ticker con el puntaje (NaN = no califica)."""
    g = {k: x[acciones] for k, x in f.items()}
    liq = g["liq"] >= config.LIQ_MIN_USD_MM
    out = {}

    ok = liq & (g["r1d"] >= 3) & (g["volx"] >= 1.5)
    out["ola_hoy"] = (g["r1d"] * g["volx"].clip(upper=6) ** 0.5 + 0.2 * g["r1s"]).where(ok)

    ok = liq & (g["r1s"] >= 8) & (g["volx5"] >= 1.3) & (g["r1d"] >= -2)
    out["ola_semana"] = (g["r1s"] * g["volx5"].clip(upper=4) ** 0.5).where(ok)

    pts = ((g["dist52"] >= -8).astype(float) + 0.5 * (g["dist52"] >= -3)
           + (g["volx5"] >= 1.3) + ((g["volx"] >= 1.5) & (g["r1d"] > 0) & (g["r1d"] < 3))
           + ((g["r1m"] > 0) & (g["r3m"] > 0))
           + 0.5 * ((g["rsi"] >= 50) & (g["rsi"] <= 68)) - 1.0 * (g["rsi"] >= 75)
           + 0.5 * (g["vol20"] < 0.75 * g["vol90"]))
    ok = liq & (g["r1d"] < 3) & (g["r1s"] < 8) & (pts >= 3) & g["dist52"].notna()
    out["pre_ola"] = (pts + g["volx5"].clip(upper=3) / 10).where(ok)

    ok = liq & g["sobre_ma200"] & (g["r1m"] > -5)
    rango = g["mom"].where(ok).rank(axis=1, pct=True)
    out["tendencia"] = g["mom"].where(ok & (rango >= 0.95))
    return out


def elegir(cand: dict, fechas_nuevas, previas: pd.DataFrame, cal) -> list:
    """Recorre las fechas nuevas en orden y elige las mejores de cada tipo, sin repetir una
    accion que ya se senalo hace menos de ENFRIAMIENTO dias (contando las ya registradas)."""
    pos = {d: i for i, d in enumerate(cal)}
    ultimo = {}
    if previas is not None and len(previas):
        for fe, tk, tp in previas[["fecha", "ticker", "tipo"]].itertuples(index=False):
            i = pos.get(pd.Timestamp(fe))
            if i is not None:
                ultimo[(tp, tk)] = max(ultimo.get((tp, tk), -10**9), i)
    elegidas = []
    for d in fechas_nuevas:
        i = pos[d]
        for tipo, tabla in cand.items():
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
