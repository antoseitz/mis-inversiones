"""Fechas de resultados trimestrales (pasadas y proximas) para la senal "ola de resultados".

Base: deriva post-resultados (Bernard y Thomas 1989): despues de una sorpresa positiva de resultados,
la accion tiende a seguir subiendo semanas. Aqui la "sorpresa" se mide por la reaccion del precio el
dia de la publicacion (subio >= 4% con volumen >= 2 veces lo normal), que no necesita datos de analistas.

Las fechas se bajan de Yahoo de a poco (MAX_POR_CORRIDA acciones por corrida) y se guardan en
universo/resultados_fechas.csv. La senal se activa recien cuando hay fechas de casi todas las acciones
liquidas (COBERTURA_MIN): si no, su historia reconstruida quedaria incompleta y sesgada.
"""
from pathlib import Path

import numpy as np
import pandas as pd

import config

ARCH = Path(__file__).resolve().parent.parent / "universo" / "resultados_fechas.csv"
COLS = ["ticker", "dia", "actualizado"]
MAX_POR_CORRIDA = 200
REFRESCAR_DIAS = 30
COBERTURA_MIN = 0.9


def leer() -> pd.DataFrame:
    if ARCH.exists():
        return pd.read_csv(ARCH, dtype=str)
    return pd.DataFrame(columns=COLS)


def _dias_reaccion(t: str, idx) -> list:
    """Dia en que el precio reacciona: si publica despues del mediodia (tras el cierre), el dia habil siguiente."""
    out = []
    for x in idx:
        x = pd.Timestamp(x)
        loc = x.tz_convert("America/New_York") if (x.tzinfo is not None and "." not in t) else x
        d = loc.tz_localize(None).normalize() if loc.tzinfo is not None else loc.normalize()
        if "." not in t and loc.hour >= 12:
            d = d + pd.offsets.BDay(1)
        out.append(d.strftime("%Y-%m-%d"))
    return sorted(set(out))


def actualizar(objetivo: list) -> pd.DataFrame:
    """Baja fechas para hasta MAX_POR_CORRIDA acciones (primero las que nunca se bajaron)."""
    import yfinance as yf
    tab = leer()
    hoy = pd.Timestamp.today().normalize()
    ult = tab.groupby("ticker")["actualizado"].max() if len(tab) else pd.Series(dtype=str)
    nunca = [t for t in objetivo if t not in ult.index]
    viejas = [t for t in objetivo if t in ult.index and (hoy - pd.Timestamp(ult[t])).days > REFRESCAR_DIAS]
    cola = (nunca + sorted(viejas, key=lambda t: ult[t]))[:MAX_POR_CORRIDA]
    nuevas, fallas = [], 0
    for t in cola:
        try:
            ed = yf.Ticker(t).get_earnings_dates(limit=12)
            dias = _dias_reaccion(t, ed.index) if ed is not None and len(ed) else []
        except Exception:
            fallas += 1
            if fallas >= 20 and not nuevas:
                break        # Yahoo esta bloqueando: se reintenta en la proxima corrida
            continue
        # se marca como revisada aunque no tenga fechas (asi no se repite cada dia)
        nuevas += [{"ticker": t, "dia": d, "actualizado": hoy.strftime("%Y-%m-%d")} for d in dias] or \
                  [{"ticker": t, "dia": "", "actualizado": hoy.strftime("%Y-%m-%d")}]
    if nuevas:
        nv = pd.DataFrame(nuevas)
        tab = pd.concat([tab[~tab["ticker"].isin(set(nv["ticker"]))], nv], ignore_index=True)
        tab = tab.drop_duplicates(["ticker", "dia"]).sort_values(["ticker", "dia"])
        ARCH.parent.mkdir(parents=True, exist_ok=True)
        tab.to_csv(ARCH, index=False)
    print(f"Fechas de resultados: {len(cola)} consultadas, {fallas} fallas, {tab['ticker'].nunique()} acciones con datos")
    return tab


def cobertura(tab: pd.DataFrame, objetivo: list) -> float:
    if not objetivo:
        return 0.0
    return len(set(tab["ticker"]) & set(objetivo)) / len(objetivo)


def candidatos(f: dict, acciones: list, tab: pd.DataFrame) -> pd.DataFrame:
    """Puntaje de "ola de resultados": el dia de reaccion a sus resultados subio >= 4% con volumen >= 2x."""
    g = {k: f[k][acciones] for k in ("r1d", "volx", "liq")}
    es_dia = pd.DataFrame(False, index=g["r1d"].index, columns=acciones)
    t2 = tab[(tab["dia"].fillna("") != "") & tab["ticker"].isin(acciones)]
    for t, x in t2.groupby("ticker"):
        dias = pd.DatetimeIndex(pd.to_datetime(x["dia"]))
        dias = dias[dias.isin(es_dia.index)]
        if "." in t:     # fuera de EE.UU. no se sabe si publico antes o despues del cierre: se aceptan los dos dias
            sig = [es_dia.index[i + 1] for i in es_dia.index.get_indexer(dias) if 0 <= i < len(es_dia.index) - 1]
            dias = dias.append(pd.DatetimeIndex(sig))
        es_dia.loc[es_dia.index.intersection(dias), t] = True
    ok = es_dia & (g["r1d"] >= 4) & (g["volx"] >= 2) & (g["liq"] >= config.CORTO_LIQ_MIN)
    return (g["r1d"] * g["volx"].clip(upper=6) ** 0.5).where(ok)


def sintetico(acciones, cal, semilla=3) -> pd.DataFrame:
    """Fechas falsas (cada ~63 dias habiles) para probar sin internet."""
    rng = np.random.default_rng(semilla)
    filas = []
    for t in acciones:
        for i in range(int(rng.integers(0, 63)), len(cal), 63):
            filas.append({"ticker": t, "dia": cal[i].strftime("%Y-%m-%d"), "actualizado": cal[-1].strftime("%Y-%m-%d")})
    return pd.DataFrame(filas, columns=COLS)


def proximos(tab: pd.DataFrame, p, dias=14) -> dict:
    """Proximas publicaciones de resultados (hasta `dias` dias corridos) y como reacciono el precio
    las veces anteriores: movimiento tipico (promedio del |cambio| ese dia) y cuantas veces subio."""
    if tab is None or tab.empty:
        return {}
    hoy = pd.Timestamp.today().normalize()
    r1d = p.cierre_bruto.pct_change(fill_method=None)
    t2 = tab[tab["dia"].fillna("") != ""].copy()
    t2["d"] = pd.to_datetime(t2["dia"])
    out = {}
    for t, x in t2.groupby("ticker"):
        fut = x[(x["d"] >= hoy) & (x["d"] <= hoy + pd.Timedelta(days=dias))]["d"]
        if fut.empty:
            continue
        pas = [d for d in x[x["d"] < hoy]["d"] if t in r1d.columns and d in r1d.index]
        mov = [float(r1d.at[d, t]) for d in pas if np.isfinite(r1d.at[d, t])][-8:]
        out[t] = {"dia": fut.min().strftime("%Y-%m-%d"), "n": len(mov),
                  "mov": float(np.mean(np.abs(mov))) if mov else None,
                  "sube": int(sum(m > 0 for m in mov)), "ultimo": mov[-1] if mov else None}
    return out
