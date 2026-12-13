"""Historial de olas: cuales funcionaron, y que tenian en comun.

"Funciono" = ganancia neta positiva (en pesos, con comision e impuestos) al plazo fijo de cada tipo.

Para que la pagina "aprenda" sin engañarse a si misma (con muchas caracteristicas, alguna siempre
parece funcionar por azar), cada patron se busca en los primeros 2/3 de las fechas y se COMPRUEBA en
el ultimo 1/3, que no se uso para encontrarlo. Solo se muestran como "se repite" los que se cumplen
en las dos partes. La regla de compra NO se cambia sola: los patrones confirmados se muestran para
decidir con calma si vale la pena incorporarlos.
"""
import numpy as np
import pandas as pd

import config
from motor import registro

TIPOS = ["ola_hoy", "ola_semana", "pre_ola", "corto"]
MIN_N = 30          # casos minimos por tramo, en CADA mitad
MIN_DIF = 0.05      # diferencia minima en % que funcionaron vs el total (5 puntos)
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes"]

# (columna, nombre, tramos [(etiqueta, desde, hasta)]) -- fijados de antemano, no ajustados
TRAMOS = [
    ("rsi", "RSI el día de la señal", [("bajo 50", -1, 50), ("50 a 60", 50, 60), ("60 a 70", 60, 70), ("70 a 80", 70, 80), ("80 o más", 80, 101)]),
    ("r1d", "Subida del día", [("menos de 3%", -99, 3), ("3% a 5%", 3, 5), ("5% a 10%", 5, 10), ("10% o más", 10, 999)]),
    ("r1s", "Subida en 5 días", [("cayó", -99, 0), ("0% a 5%", 0, 5), ("5% a 10%", 5, 10), ("10% a 20%", 10, 20), ("20% o más", 20, 999)]),
    ("volx", "Volumen vs normal", [("menos de 1,5x", 0, 1.5), ("1,5x a 2x", 1.5, 2), ("2x a 3x", 2, 3), ("3x a 5x", 3, 5), ("5x o más", 5, 1e9)]),
    ("dist52", "Distancia a su máximo del año", [("más de 30% abajo", -101, -30), ("15% a 30% abajo", -30, -15), ("5% a 15% abajo", -15, -5), ("a menos de 5%", -5, 1)]),
    ("momr", "Momentum 12 meses (vs las demás)", [("30% más bajo", -1, 0.3), ("medio", 0.3, 0.7), ("30% más alto", 0.7, 1.01)]),
    ("liq", "Transado al día (US$ millones)", [("menos de 5", 0, 5), ("5 a 20", 5, 20), ("20 a 100", 20, 100), ("100 o más", 100, 1e12)]),
    ("vol20", "Volatilidad (anual)", [("menos de 25%", 0, 25), ("25% a 40%", 25, 40), ("40% a 60%", 40, 60), ("60% o más", 60, 1e9)]),
]
CATEGORIAS = [("ma", "Sobre su promedio de 200 días"), ("reg", "Mercado (S&P 500)"), ("mercado", "Bolsa"),
              ("sector", "Sector"), ("dia", "Día de la semana")]


def retorno_usd(d, p):
    """Retorno bruto EN DOLARES (compra a la apertura de t+1, venta al cierre de t+h), sin comision:
    es lo que ganas en Fintual comprando con dolares que ya tienes (sin cambio de moneda)."""
    if p is None or getattr(p, "a_usd", None) is None:
        return pd.Series(np.nan, index=d.index)
    cl = (p.cierre_bruto * p.a_usd).bfill(limit=4)
    ent = (p.apertura * p.a_usd).bfill(limit=4).shift(-1)
    cache, out = {}, []
    for fe, t, h in zip(d["fecha"], d["ticker"], d["h"]):
        h = int(h)
        if h not in cache:
            cache[h] = cl.shift(-h) / ent - 1
        tab = cache[h]
        out.append(tab.at[fe, t] if (fe in tab.index and t in tab.columns) else np.nan)
    return pd.Series(out, index=d.index, dtype=float)


def armar(senales, res, f, info, p=None) -> pd.DataFrame:
    """Una fila por ola cerrada, con sus caracteristicas el dia de la senal y su resultado."""
    s = senales[senales["tipo"].isin(TIPOS)][["id", "fecha", "ticker", "nombre", "tipo", "origen"]]
    r = res[["id", "h", "fecha_salida", "ret_neto", "exceso_spy", "spy"]]
    d = s.merge(r, on="id")
    d = d[d["h"] == d["tipo"].map(config.PLAZO)].dropna(subset=["ret_neto"]).copy()
    if d.empty:
        return d
    d["fecha"] = pd.to_datetime(d["fecha"])
    momr = f["mom"].rank(axis=1, pct=True)
    spy_ma = f["sobre_ma200"][config.BENCHMARK] if config.BENCHMARK in f["sobre_ma200"] else None

    def tomar(tabla, col=None):
        idx, cols = tabla.index, tabla.columns
        out = []
        for fe, t in zip(d["fecha"], d["ticker"]):
            out.append(tabla.at[fe, t] if (fe in idx and t in cols) else np.nan)
        return out

    for c in ["rsi", "r1d", "r1s", "volx", "dist52", "liq", "vol20"]:
        d[c] = pd.to_numeric(pd.Series(tomar(f[c]), index=d.index), errors="coerce")
    d["momr"] = pd.to_numeric(pd.Series(tomar(momr), index=d.index), errors="coerce")
    ma = pd.Series(tomar(f["sobre_ma200"]), index=d.index)
    d["ma"] = np.where(ma.isna(), None, np.where(ma.astype(float) > 0, "sí", "no"))
    d["reg"] = [None if spy_ma is None or fe not in spy_ma.index else ("en alza" if bool(spy_ma.at[fe]) else "en baja")
                for fe in d["fecha"]]
    sec = info["sector"] if "sector" in info else pd.Series(dtype=str)
    d["sector"] = [sec.get(t) if isinstance(sec.get(t), str) and sec.get(t) else None for t in d["ticker"]]
    d["mercado"] = [registro.mercado(t, x or "") for t, x in zip(d["ticker"], d["sector"])]
    d["dia"] = [DIAS[fe.weekday()] if fe.weekday() < 5 else None for fe in d["fecha"]]
    d["ok"] = d["ret_neto"] > 0
    # solo acciones de Nueva York (las que se compran en Fintual con dolares)
    d["usd"] = retorno_usd(d, p).where(np.array([not registro.sufijo(t) for t in d["ticker"]]))
    return d.sort_values(["fecha", "ticker"])


def _tramo(serie, desde, hasta):
    return (serie >= desde) & (serie < hasta)


def _grupos(d):
    """(caracteristica, nombre, tramo, mascara) para todos los tramos y categorias."""
    for col, nom, tr in TRAMOS:
        for lab, a, b in tr:
            yield col, nom, lab, _tramo(d[col], a, b)
    for col, nom in CATEGORIAS:
        for v in d[col].dropna().unique():
            if col == "sector" and str(v).startswith("Asia"):
                continue   # "Asia (ADR)" es lo mismo que la bolsa "Asia (ADR en Nueva York)": no contarlo dos veces
            yield col, nom, str(v), d[col] == v


def _periodos(fechas, h):
    if not len(fechas):
        return 0
    cal = pd.Series(sorted(set(fechas)))
    return int(((cal - cal.iloc[0]).dt.days // max(1, int(h * 7 / 5))).nunique())


def analizar(d, tipo):
    g = d[d["tipo"] == tipo]
    if len(g) < 2 * MIN_N:
        return {"n": int(len(g))}
    h = config.PLAZO[tipo]
    corte = g["fecha"].quantile(2 / 3)
    ent, prueba = g[g["fecha"] <= corte], g[g["fecha"] > corte]
    base_e, base_p = ent["ok"].mean(), prueba["ok"].mean()
    filas = []
    for col, nom, lab, m in _grupos(g):
        me, mp = m.loc[ent.index], m.loc[prueba.index]
        ne, np_ = int(me.sum()), int(mp.sum())
        if ne + np_ < MIN_N:
            continue
        x = g[m]
        fe = ent[me]["ok"].mean() if ne else np.nan
        fp = prueba[mp]["ok"].mean() if np_ else np.nan
        dif_e, dif_p = fe - base_e, fp - base_p
        estado = "poca evidencia"
        if ne >= MIN_N and np_ >= MIN_N // 2:
            # en la parte de prueba se exige al menos la mitad de la diferencia (no basta con "apenas mejor")
            if dif_e >= MIN_DIF and dif_p >= MIN_DIF / 2:
                estado = "se repite"
            elif dif_e <= -MIN_DIF and dif_p <= -MIN_DIF / 2:
                estado = "se repite (en contra)"
            elif abs(dif_e) >= MIN_DIF:
                estado = "no se repitió"
            else:
                estado = "sin diferencia"
        filas.append({"col": col, "car": nom, "tramo": lab, "n": int(len(x)), "per": _periodos(x["fecha"], h),
                      "pct": float(x["ok"].mean()), "media": float(x["ret_neto"].mean()),
                      "pct_ent": None if np.isnan(fe) else float(fe), "n_ent": ne,
                      "pct_prueba": None if np.isnan(fp) else float(fp), "n_prueba": np_,
                      "dif": float(x["ok"].mean() - g["ok"].mean()), "estado": estado})
    # "Receta" aprendida SOLO con los primeros 2/3 y medida en el ultimo 1/3
    cand = [f for f in filas if f["pct_ent"] is not None and f["n_ent"] >= MIN_N and f["pct_ent"] - base_e >= MIN_DIF]
    mejor = {}
    for f in cand:   # una condicion por caracteristica (la mejor en los primeros 2/3): los tramos se excluyen entre si
        if f["col"] not in mejor or f["pct_ent"] > mejor[f["col"]]["pct_ent"]:
            mejor[f["col"]] = f
    buenas = list(mejor.values())
    malas = [f for f in filas if f["pct_ent"] is not None and f["n_ent"] >= MIN_N and f["pct_ent"] - base_e <= -MIN_DIF]
    receta = None
    if buenas:
        masc = {(c, l): m for c, _, l, m in _grupos(g)}
        pts = sum(masc[(f["col"], f["tramo"])].astype(int) for f in buenas)
        pts -= sum(masc[(f["col"], f["tramo"])].astype(int) for f in malas) if malas else 0
        umbral = 1 if len(buenas) < 3 else 2
        sel_p = prueba[pts.loc[prueba.index] >= umbral]
        receta = {"condiciones": [f"{f['car']}: {f['tramo']}" for f in buenas],
                  "evitar": [f"{f['car']}: {f['tramo']}" for f in malas], "minimo": umbral,
                  "prueba_n": int(len(sel_p)), "prueba_pct": float(sel_p["ok"].mean()) if len(sel_p) else None,
                  "prueba_media": float(sel_p["ret_neto"].mean()) if len(sel_p) else None,
                  "base_prueba_pct": float(base_p), "base_prueba_media": float(prueba["ret_neto"].mean()),
                  "desde_prueba": str(prueba["fecha"].min().date()) if len(prueba) else None}
    return {"n": int(len(g)), "per": _periodos(g["fecha"], h), "pct": float(g["ok"].mean()),
            "media": float(g["ret_neto"].mean()), "mediana": float(g["ret_neto"].median()),
            "exceso": float(g["exceso_spy"].mean()), "corte": str(corte.date()), "patrones": filas, "receta": receta}


def historial(senales, res, f, info, dias_filas=400, p=None):
    d = armar(senales, res, f, info, p)
    out = {"plazo": {t: config.PLAZO[t] for t in TIPOS}, "analisis": {}, "filas": [],
           "cols": ["fecha", "ticker", "nombre", "tipo", "mercado", "sector", "rsi", "r1d", "r1s", "volx", "dist52",
                    "momr", "liq", "ma", "reg", "neto", "spy", "salida", "origen", "usd"]}
    if d.empty:
        return out
    out["analisis_usd"] = {}
    du = d[d["usd"].notna()].copy()
    du["ret_neto"] = du["usd"]; du["ok"] = du["usd"] > 0      # en dolares, sin comision
    for t in TIPOS:
        out["analisis"][t] = analizar(d, t)
        out["analisis_usd"][t] = analizar(du, t)
    r = lambda x, k=4: None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), k)
    desde = d["fecha"].max() - pd.Timedelta(days=dias_filas)
    for x in d[d["fecha"] >= desde].itertuples():
        out["filas"].append([str(x.fecha.date()), x.ticker, str(x.nombre)[:40], x.tipo, x.mercado, x.sector,
                             r(x.rsi, 1), r(x.r1d, 2), r(x.r1s, 2), r(x.volx, 2), r(x.dist52, 1), r(x.momr, 2),
                             r(x.liq, 1), x.ma, x.reg, r(x.ret_neto), r(x.spy), str(x.fecha_salida)[:10], x.origen, r(x.usd)])
    return out


# ---------------- usar lo aprendido: "ola aprendida" ----------------
# Se usan SOLO los patrones confirmados (se repitieron en la parte de prueba). La probabilidad estimada
# de que funcione = % del total + la diferencia de cada patron confirmado que la ola cumple (suma simple).
# Se registra como un tipo de senal aparte y se mide en vivo: si no le gana a la ola normal, se ve.
APRENDIDAS = {"ola_aprendida": "ola_hoy", "preola_aprendida": "pre_ola"}
MEJORA_MIN = 0.04   # solo olas que, segun lo aprendido, funcionarian 4 puntos mas que el promedio


def aprender(senales, res, f, info):
    d = armar(senales, res, f, info)
    return {t: analizar(d, t) for t in set(APRENDIDAS.values())} if not d.empty else {}


def puntuar(cand_tipo: pd.DataFrame, fechas, f, info, A: dict) -> pd.DataFrame:
    """Probabilidad estimada (segun patrones confirmados) para las olas candidatas de las fechas dadas.
    Devuelve una tabla como cand (fechas x tickers) con NaN donde no aplica."""
    out = pd.DataFrame(np.nan, index=cand_tipo.index, columns=cand_tipo.columns)
    pat = [p for p in (A or {}).get("patrones", []) if p["estado"] in ("se repite", "se repite (en contra)")]
    if not pat or "pct" not in A:
        return out
    filas = [(fe, t) for fe in fechas if fe in cand_tipo.index for t in cand_tipo.columns[cand_tipo.loc[fe].notna()]]
    if not filas:
        return out
    x = pd.DataFrame(filas, columns=["fecha", "ticker"])
    x["tipo"] = "_"; x["id"] = range(len(x))
    momr = f["mom"].rank(axis=1, pct=True)
    g = lambda tab: [tab.at[fe, t] if (fe in tab.index and t in tab.columns) else np.nan for fe, t in filas]
    for c in ["rsi", "r1d", "r1s", "volx", "dist52", "liq", "vol20"]:
        x[c] = pd.to_numeric(pd.Series(g(f[c])), errors="coerce")
    x["momr"] = pd.to_numeric(pd.Series(g(momr)), errors="coerce")
    ma = pd.Series(g(f["sobre_ma200"]))
    x["ma"] = np.where(ma.isna(), None, np.where(ma.astype(float) > 0, "sí", "no"))
    spy = f["sobre_ma200"][config.BENCHMARK] if config.BENCHMARK in f["sobre_ma200"] else None
    x["reg"] = [None if spy is None or fe not in spy.index else ("en alza" if bool(spy.at[fe]) else "en baja") for fe, _ in filas]
    sec = info["sector"] if "sector" in info else pd.Series(dtype=str)
    x["sector"] = [sec.get(t) if isinstance(sec.get(t), str) and sec.get(t) else None for _, t in filas]
    x["mercado"] = [registro.mercado(t, s or "") for (_, t), s in zip(filas, x["sector"])]
    x["dia"] = [DIAS[fe.weekday()] if fe.weekday() < 5 else None for fe, _ in filas]
    masc = {(c, l): m for c, _, l, m in _grupos(x)}
    # suma de diferencias, a la mitad (los rasgos se pisan entre si y el pasado exagera) y con tope de +-20 puntos
    suma = pd.Series(0.0, index=x.index)
    for p in pat:
        m = masc.get((p["col"], p["tramo"]))
        if m is not None:
            suma = suma + m.fillna(False).astype(float) * p["dif"]
    est = (A["pct"] + (0.5 * suma).clip(-0.20, 0.20)).clip(0.02, 0.98)
    for (fe, t), v in zip(filas, est):
        if v >= A["pct"] + MEJORA_MIN:
            out.at[fe, t] = round(float(v), 4)
    return out
