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
              "cierre_clp", "origen", "registrado_utc", "rsi"]
COLS_RES = ["id", "h", "fecha_salida", "ret_apertura", "ret_cierre", "ret_neto", "spy", "base",
            "exceso_spy", "exceso_base", "costo_ida_vuelta", "nota", "calculado_utc", "ola_5d"]
ESPERA_SIN_PRECIO = 15     # dias habiles que se espera un precio antes de darlo por perdido


def leer(f, cols):
    if f.exists() and f.stat().st_size > 0:
        return pd.read_csv(f, dtype={"id": str}, low_memory=False)
    return pd.DataFrame(columns=cols)


def agregar(f, filas: pd.DataFrame, cols):
    if filas.empty:
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not f.exists() or f.stat().st_size == 0
    if not nuevo:
        migrar_columnas(f, cols)
    filas[cols].to_csv(f, mode="a", header=nuevo, index=False, float_format="%.6g")


def migrar_columnas(f, cols):
    """Si el archivo fue escrito con menos columnas (version anterior), se reescribe con las nuevas
    (vacias en las filas antiguas). Asi agregar una columna no rompe el registro."""
    with open(f, encoding="utf-8") as fh:
        cabecera = fh.readline().strip().split(",")
    if cabecera == list(cols):
        return
    d = pd.read_csv(f, dtype={"id": str}, low_memory=False)
    for c in cols:
        if c not in d:
            d[c] = np.nan
    d[list(cols)].to_csv(f, index=False, float_format="%.6g")
    print(f"  {f.name}: columnas actualizadas {len(cabecera)} -> {len(cols)}")


def sufijo(ticker: str) -> str:
    return "." + ticker.rsplit(".", 1)[1] if "." in ticker else ""


def costo_lado(donde: str) -> float:
    apps = [a for a in str(donde).split("|") if a in config.COSTO_POR_LADO]
    return min(config.COSTO_POR_LADO[a] for a in apps) if apps else max(config.COSTO_POR_LADO.values())


def retornos_futuros(p, acciones):
    """Para cada h: tabla fecha-de-senal x ticker con el retorno en CLP de comprar en t+1 y vender en t+h.
    Solo usa precios reales (no rellenados): si t+1 o t+h es feriado para esa accion, se compra o
    vende en el siguiente dia que cotice (hasta 4 dias despues), con el dolar de ese dia."""
    cl = p.cierre_bruto * p.a_clp
    op = p.apertura * p.a_clp
    cl_sig = cl.bfill(limit=4)
    ent_ap = op.bfill(limit=4).shift(-1)
    ent_ci = cl_sig.shift(-1)
    ult_valido = cl.ffill()
    out = {}
    for h in config.HORIZONTES:
        salida = cl_sig.shift(-h)
        ap = salida / ent_ap - 1
        out[h] = {"ap": ap, "ci": salida / ent_ci - 1, "base": ap[acciones].mean(axis=1),
                  "ap_ultimo": ult_valido.shift(-h) / ent_ap - 1,
                  "ci_ultimo": ult_valido.shift(-h) / ent_ci - 1}
    return out


def evaluar(senales: pd.DataFrame, hechos: pd.DataFrame, p, instr, acciones) -> pd.DataFrame:
    if senales.empty:
        return pd.DataFrame(columns=COLS_RES)
    cal = p.cierre.index
    pos = {d: i for i, d in enumerate(cal)}
    ya = set(zip(hechos["id"], hechos["h"].astype(int))) if len(hechos) else set()
    fut = retornos_futuros(p, acciones)
    donde = instr.set_index("ticker")["donde"].to_dict()
    # ¿se hizo ola? subio >= 3% en un dia con volumen >= 1,5x en los 5 dias siguientes a la senal
    r1d = p.cierre.pct_change(fill_method=None) * 100
    volx = p.volumen / p.volumen.shift(1).rolling(20, min_periods=15).mean()
    ola = ((r1d >= 3) & (volx >= 1.5)).astype(float)
    ola_5d = (ola.shift(-1) + ola.shift(-2) + ola.shift(-3) + ola.shift(-4) + ola.shift(-5)) > 0

    bm = config.BENCHMARK
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    filas = []
    for s in senales.itertuples(index=False):
        d = pd.Timestamp(s.fecha)
        i = pos.get(d)
        if i is None:
            continue
        c = config.COSTO_CHILE if sufijo(s.ticker) == ".SN" else costo_lado(donde.get(s.ticker, ""))
        imp = config.IMPUESTO_POR_BOLSA.get(sufijo(s.ticker), 0.0)
        for h in config.HORIZONTES:
            if (s.id, h) in ya or i + h > len(cal) - 1:
                continue
            vencida = i + h + ESPERA_SIN_PRECIO <= len(cal) - 1
            nota = ""
            if s.ticker not in p.cierre:
                if vencida:   # salio del universo y ya no hay precios: queda anotada, sin numero
                    filas.append({"id": s.id, "h": h, "fecha_salida": cal[i + h].strftime("%Y-%m-%d"),
                                  "nota": "sin precios", "calculado_utc": ahora})
                continue
            ap = fut[h]["ap"].at[d, s.ticker]
            ci = fut[h]["ci"].at[d, s.ticker]
            if not np.isfinite(ap):
                if not vencida:
                    continue          # todavia puede llegar el precio (feriado, Yahoo atrasado)
                ap = fut[h]["ap_ultimo"].at[d, s.ticker]
                ci = fut[h]["ci_ultimo"].at[d, s.ticker]
                nota = "ultimo precio disponible" if np.isfinite(ap) else "sin precios"
            spy = fut[h]["ap"].at[d, bm]
            base = fut[h]["base"].at[d]
            if not np.isfinite(spy):
                continue
            neto = (1 + ap) * (1 - c) ** 2 * (1 - imp) - 1
            filas.append({"id": s.id, "h": h, "fecha_salida": cal[i + h].strftime("%Y-%m-%d"),
                          "ret_apertura": ap, "ret_cierre": ci, "ret_neto": neto, "spy": spy, "base": base,
                          "exceso_spy": neto - spy, "exceso_base": neto - base,
                          "costo_ida_vuelta": 1 - (1 - c) ** 2 * (1 - imp), "nota": nota,
                          "calculado_utc": ahora,
                          "ola_5d": int(bool(ola_5d.at[d, s.ticker])) if (h == 5 and s.ticker in ola_5d) else None})
    return pd.DataFrame(filas, columns=COLS_RES)


def _stats(g: pd.DataFrame, h: int) -> dict:
    sin = int(g["ret_neto"].isna().sum())
    g = g[g["ret_neto"].notna()]
    n = len(g)
    if n == 0:
        return {"n": 0, "sin_precio": sin}
    m, s = g["ret_neto"].mean(), g["ret_neto"].std()
    # Las ventanas de h dias se traslapan: 50 senales en la misma semana son casi un solo dato.
    # "periodos" cuenta cuantos tramos de h dias habiles distintos tienen al menos una senal.
    dias = np.busday_count(np.datetime64("2000-01-03"), pd.to_datetime(g["fecha"]).values.astype("datetime64[D]"))
    return {
        "n": n, "sin_precio": sin, "periodos": int(len(np.unique(dias // h))),
        "pct_ola_5d": float(g["ola_5d"].mean()) if "ola_5d" in g and g["ola_5d"].notna().any() else None,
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


EUROPA_SUF = {".L", ".DE", ".PA", ".AS", ".MC", ".MI", ".BR", ".VI", ".LS", ".HE", ".IR", ".SW", ".ST", ".CO", ".OL",
              ".WA", ".BD"}
OTROS_SUF = {".SS": "China", ".SZ": "China", ".SA": "Brasil", ".SN": "Chile", ".MX": "México", ".TO": "Canadá",
             ".JK": "Indonesia", ".BK": "Tailandia", ".IS": "Turquía", ".TA": "Israel", ".JO": "Sudáfrica",
             ".AX": "Australia", ".SI": "Singapur", ".KL": "Malasia", ".SR": "Medio Oriente", ".QA": "Medio Oriente",
             ".KW": "Medio Oriente", ".CA": "Medio Oriente", ".CL": "Colombia", ".PS": "Filipinas", ".VN": "Vietnam", ".NZ": "Australia"}


def mercado(t: str, sector: str = "") -> str:
    suf = sufijo(t)
    if not suf:
        return "Asia (ADR en Nueva York)" if sector == "Asia (ADR)" else "EE.UU."
    if suf in EUROPA_SUF:
        return "Europa"
    return {".T": "Japón", ".HK": "Hong Kong", ".KS": "Corea", ".KQ": "Corea", ".TW": "Taiwán",
            ".NS": "India", ".BO": "India"}.get(suf) or OTROS_SUF.get(suf, "Otros")


def marcador(senales: pd.DataFrame, res: pd.DataFrame, instr: pd.DataFrame = None) -> dict:
    out = {"tipos": {}, "plazo": config.PLAZO, "veredicto": {}, "por_mercado": {}, "por_rsi": {}, "por_dist52": {}}
    if res.empty:
        return out
    cols = ["id", "tipo", "origen", "fecha", "ticker"] + [c for c in ("rsi", "dist52") if c in senales]
    r = res.merge(senales[cols], on="id", how="inner")
    sector = instr.set_index("ticker")["sector"].fillna("").to_dict() if instr is not None else {}
    r["mercado"] = [mercado(t, sector.get(t, "")) for t in r["ticker"]]
    for tipo in config.NOMBRES_SENAL:
        out["tipos"][tipo] = {}
        for h in config.HORIZONTES:
            g = r[(r["tipo"] == tipo) & (r["h"] == h)]
            out["tipos"][tipo][str(h)] = {"todas": _stats(g, h), "vivo": _stats(g[g["origen"] == "vivo"], h)}
        # veredicto al plazo fijo: manda lo "en vivo" cuando ya hay suficiente; si no, lo retro
        h = config.PLAZO[tipo]
        viv, tod = out["tipos"][tipo][str(h)]["vivo"], out["tipos"][tipo][str(h)]["todas"]
        base = viv if viv.get("periodos", 0) >= config.MIN_PERIODOS else tod
        out["veredicto"][tipo] = {
            "fuente": "vivo" if base is viv else "todas",
            "suficiente": base.get("periodos", 0) >= config.MIN_PERIODOS,
            "le_gana_a_spy": bool(base.get("n") and base["exceso_spy"] > 0),
            "le_gana_al_promedio": bool(base.get("n") and base["exceso_base"] > 0),
        }
        g = r[(r["tipo"] == tipo) & (r["h"] == h)]
        out["por_mercado"][tipo] = {m: _stats(x, h) for m, x in g.groupby("mercado")}
        # Resultado segun que tan "recalentada" estaba la accion el dia de la senal (RSI 14 dias).
        if "rsi" in g:
            rsi = pd.to_numeric(g["rsi"], errors="coerce")
            out["por_rsi"][tipo] = {nom: _stats(g[(rsi >= lo) & (rsi < hi)], h)
                                    for nom, lo, hi in TRAMOS_RSI}
        if "dist52" in g:
            d52 = pd.to_numeric(g["dist52"], errors="coerce")
            out["por_dist52"][tipo] = {nom: _stats(g[(d52 >= lo) & (d52 < hi)], h) for nom, lo, hi in TRAMOS_DIST52}
    return out


# Tramos de RSI fijados de antemano (70 = "sobrecompra" de manual)
TRAMOS_RSI = [("<60", -1, 60), ("60-70", 60, 70), (">=70", 70, 101)]
# distancia al maximo de 52 semanas (%): en el maximo, cerca, mas lejos
TRAMOS_DIST52 = [("a menos de 2%", -2, 1), ("2% a 5% abajo", -5, -2), ("5% a 15% abajo", -15, -5), ("más de 15% abajo", -101, -15)]
