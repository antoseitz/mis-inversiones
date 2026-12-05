"""Registro permanente de senales y de sus resultados.

registro/senales.csv     una fila por senal emitida. Solo se agregan filas, nunca se borran.
registro/resultados.csv  una fila por (senal, horizonte) cuando ese plazo ya se cumplio.
                         Una vez escrita no se recalcula: queda congelada aunque Yahoo cambie datos.

Como se mide (sin mirar el futuro):
  - la senal se calcula con el cierre del dia t
  - compra:  apertura del dia t+1 (variante: cierre del dia t+1, para ver si conviene esperar)
  - venta:   cierre del dia t+h
  - todo en CLP: el precio se multiplica por el tipo de cambio de cada dia
    (para la apertura se usa el tipo de cambio de cierre de ese mismo dia: aproximacion)
  - neto: se descuenta el costo de la app mas barata, al comprar y al vender
  - se compara contra comprar SPY en la misma ventana (sin costo: es "no hacer nada")
    y contra el promedio de todas las acciones del universo en esa ventana
"""
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import config

RAIZ = Path(__file__).resolve().parent.parent
F_SENALES = RAIZ / "registro" / "senales.csv"
F_RESULT = RAIZ / "registro" / "resultados.csv"

COLS_SENAL = ["id", "fecha", "ticker", "nombre", "tipo", "puntaje", "cierre_local", "moneda",
              "cierre_clp", "origen", "registrado_utc"]
COLS_RES = ["id", "h", "fecha_salida", "ret_apertura", "ret_cierre", "ret_neto", "spy", "base",
            "exceso_spy", "exceso_base", "costo_ida_vuelta", "calculado_utc"]


def leer(f, cols):
    if f.exists() and f.stat().st_size > 0:
        d = pd.read_csv(f, dtype={"id": str})
        return d
    return pd.DataFrame(columns=cols)


def agregar(f, filas: pd.DataFrame, cols):
    if filas.empty:
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not f.exists() or f.stat().st_size == 0
    filas[cols].to_csv(f, mode="a", header=nuevo, index=False, float_format="%.6g")


def costo_lado(donde: str) -> float:
    apps = [a for a in str(donde).split("|") if a in config.COSTO_POR_LADO]
    return min(config.COSTO_POR_LADO[a] for a in apps) if apps else max(config.COSTO_POR_LADO.values())


def retornos_futuros(p, acciones):
    """Para cada h: tabla fecha-de-senal x ticker con el retorno en CLP de comprar en t+1 y vender en t+h."""
    cl = p.cierre * p.a_clp
    op = p.apertura * p.a_clp
    out = {}
    for h in config.HORIZONTES:
        salida = cl.shift(-h)
        ap = salida / op.shift(-1) - 1
        ci = salida / cl.shift(-1) - 1
        out[h] = {"ap": ap, "ci": ci, "base": ap[acciones].mean(axis=1)}
    return out


def evaluar(senales: pd.DataFrame, hechos: pd.DataFrame, p, instr, acciones) -> pd.DataFrame:
    if senales.empty:
        return pd.DataFrame(columns=COLS_RES)
    cal = p.cierre.index
    pos = {d: i for i, d in enumerate(cal)}
    ya = set(zip(hechos["id"], hechos["h"].astype(int))) if len(hechos) else set()
    fut = retornos_futuros(p, acciones)
    donde = instr.set_index("ticker")["donde"].to_dict()
    bm = config.BENCHMARK
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    filas = []
    for s in senales.itertuples(index=False):
        d = pd.Timestamp(s.fecha)
        i = pos.get(d)
        if i is None or s.ticker not in p.cierre:
            continue
        c = costo_lado(donde.get(s.ticker, ""))
        for h in config.HORIZONTES:
            if (s.id, h) in ya or i + h > len(cal) - 1:
                continue
            ap = fut[h]["ap"].at[d, s.ticker]
            ci = fut[h]["ci"].at[d, s.ticker]
            spy = fut[h]["ap"].at[d, bm]
            base = fut[h]["base"].at[d]
            if not np.isfinite(ap):
                continue
            neto = (1 + ap) * (1 - c) ** 2 - 1
            filas.append({"id": s.id, "h": h, "fecha_salida": cal[i + h].strftime("%Y-%m-%d"),
                          "ret_apertura": ap, "ret_cierre": ci, "ret_neto": neto, "spy": spy, "base": base,
                          "exceso_spy": neto - spy, "exceso_base": neto - base,
                          "costo_ida_vuelta": 1 - (1 - c) ** 2, "calculado_utc": ahora})
    return pd.DataFrame(filas, columns=COLS_RES)


def _stats(g: pd.DataFrame) -> dict:
    n = len(g)
    if n == 0:
        return {"n": 0}
    m, s = g["ret_neto"].mean(), g["ret_neto"].std()
    return {
        "n": n,
        "media_neta": m,
        "mediana_neta": g["ret_neto"].median(),
        "pct_ganadoras": (g["ret_neto"] > 0).mean(),
        "media_spy": g["spy"].mean(),
        "exceso_spy": g["exceso_spy"].mean(),
        "pct_gana_a_spy": (g["exceso_spy"] > 0).mean(),
        "exceso_base": g["exceso_base"].mean(),
        "media_apertura": g["ret_apertura"].mean(),
        "media_cierre": g["ret_cierre"].mean(),
        "peor": g["ret_neto"].min(),
        "mejor": g["ret_neto"].max(),
        # t "ingenuo": las ventanas se traslapan, asi que exagera la confianza. Solo orientativo.
        "t": float(m / (s / np.sqrt(n))) if n > 2 and s > 0 else None,
    }


def marcador(senales: pd.DataFrame, res: pd.DataFrame) -> dict:
    if res.empty:
        return {"tipos": {}, "mejor_h": {}, "le_gana_a_spy": {}}
    r = res.merge(senales[["id", "tipo", "origen", "fecha"]], on="id", how="inner")
    out = {"tipos": {}, "mejor_h": {}, "le_gana_a_spy": {}}
    for tipo in config.NOMBRES_SENAL:
        out["tipos"][tipo] = {}
        mejor, mejor_val = None, -np.inf
        for h in config.HORIZONTES:
            g = r[(r["tipo"] == tipo) & (r["h"] == h)]
            todos = _stats(g)
            out["tipos"][tipo][str(h)] = {"todas": todos, "vivo": _stats(g[g["origen"] == "vivo"])}
            # el "mejor plazo" pide una muestra minima y se juzga por cuanto le gano a SPY
            if todos["n"] >= 30 and todos["exceso_spy"] > mejor_val:
                mejor, mejor_val = h, todos["exceso_spy"]
        out["mejor_h"][tipo] = mejor
        out["le_gana_a_spy"][tipo] = bool(mejor is not None and mejor_val > 0)
    return out
