"""Descarga de precios (Yahoo Finance) y conversion a pesos chilenos.

Devuelve un `Panel`: tablas fecha x ticker de apertura, cierre y volumen en moneda local, mas el
factor para pasar cada ticker a CLP y a USD en cada fecha. El calendario comun son los dias en que
opero la bolsa de EE.UU.; feriados europeos se rellenan con el ultimo cierre (volumen vacio).
"""
import time
from dataclasses import dataclass

import numpy as np
import pandas as pd

# moneda -> (ticker Yahoo, invertir)  invertir=True: el ticker cotiza "monedas por 1 USD"
FX_YAHOO = {
    "CLP": ("CLP=X", True),      # pesos por dolar
    "EUR": ("EURUSD=X", False),  # dolares por euro
    "GBP": ("GBPUSD=X", False),
    "CHF": ("CHF=X", True),
    "SEK": ("SEK=X", True),
    "DKK": ("DKK=X", True),
    "NOK": ("NOK=X", True),
    "JPY": ("JPY=X", True),
    "HKD": ("HKD=X", True),
    "KRW": ("KRW=X", True),
    "TWD": ("TWD=X", True),
    "INR": ("INR=X", True),
}


def fx_yahoo(moneda):
    """Ticker de Yahoo para pasar la moneda a dolares. Las que no estan en la lista: 'XXX=X'
    (cuantas unidades por 1 USD)."""
    return FX_YAHOO.get(moneda, (f"{moneda}=X", True))


@dataclass
class Panel:
    apertura: pd.DataFrame
    cierre: pd.DataFrame
    cierre_bruto: pd.DataFrame   # sin rellenar feriados (NaN si ese dia no cotizo)
    volumen: pd.DataFrame
    a_clp: pd.DataFrame      # multiplicar precio local por esto = precio en CLP
    a_usd: pd.DataFrame
    usdclp: pd.Series


def _bajar(tickers, periodo, lote=150):
    import yfinance as yf
    partes = {"Open": [], "Close": [], "Volume": []}
    for i in range(0, len(tickers), lote):
        grupo = tickers[i:i + lote]
        df = pd.DataFrame()
        for intento in range(3):
            try:
                df = yf.download(grupo, period=periodo, interval="1d", auto_adjust=True, progress=False,
                                 threads=True, group_by="column")
                break
            except Exception as e:  # Yahoo a veces corta: esperar y reintentar
                print(f"  lote {i}: {e.__class__.__name__}, reintento")
                time.sleep(20 * (intento + 1))
        if df.empty:
            continue
        for campo in partes:
            if isinstance(df.columns, pd.MultiIndex):
                partes[campo].append(df[campo])
            else:
                partes[campo].append(df[[campo]].rename(columns={campo: grupo[0]}))
        time.sleep(3)
    out = {}
    for campo, lst in partes.items():
        t = pd.concat(lst, axis=1) if lst else pd.DataFrame()
        out[campo] = t.loc[:, ~t.columns.duplicated()]
    return out


def descargar(instr: pd.DataFrame, periodo: str, benchmark: str) -> Panel:
    tickers = instr["ticker"].tolist()
    print(f"Descargando {len(tickers)} instrumentos ({periodo})...")
    d = _bajar(tickers, periodo)
    faltan = [t for t in tickers if t not in d["Close"] or d["Close"][t].notna().sum() == 0]
    if faltan and len(faltan) < len(tickers):
        print(f"  {len(faltan)} sin datos, reintento: {faltan[:10]}...")
        time.sleep(30)
        d2 = _bajar(faltan, periodo, lote=50)
        for campo in d:
            if not d2[campo].empty:
                d[campo] = pd.concat([d[campo].drop(columns=[c for c in d2[campo] if c in d[campo]]),
                                      d2[campo]], axis=1)
    monedas = sorted((set(instr["moneda"]) | {"CLP"}) - {"USD"})
    fx = _bajar([fx_yahoo(m)[0] for m in monedas], periodo, lote=40)["Close"]
    return armar_panel(instr, d["Open"], d["Close"], d["Volume"], fx, benchmark)


def armar_panel(instr, op, cl, vo, fx_raw, benchmark) -> Panel:
    """Alinea todo al calendario del benchmark y calcula los factores de conversion."""
    def norm(t):
        t = t.copy()
        idx = pd.to_datetime(t.index)
        t.index = (idx.tz_localize(None) if idx.tz is not None else idx).normalize()
        return t[~t.index.duplicated(keep="last")].sort_index()
    op, cl, vo, fx_raw = (norm(t) for t in (op, cl, vo, fx_raw))
    cal = cl[benchmark].dropna().index
    cl_ok = cl.reindex(cal)
    cierre = cl_ok.ffill(limit=5)
    apertura = op.reindex(cal)                         # sin rellenar: si no abrio, no se pudo comprar
    volumen = vo.reindex(cal).where(cl_ok.notna())     # feriado local -> volumen desconocido
    fx = fx_raw.reindex(fx_raw.index.union(cal)).ffill().reindex(cal)

    usd_por = {"USD": pd.Series(1.0, index=cal)}
    for m in set(instr["moneda"]) | {"CLP"}:
        tk, inv = fx_yahoo(m)
        if tk in fx:
            usd_por[m] = 1 / fx[tk] if inv else fx[tk]
    usdclp = 1 / usd_por["CLP"]                        # pesos por dolar

    info = instr.set_index("ticker")
    cols = [c for c in cierre.columns if c in info.index and info.loc[c, "moneda"] in usd_por]
    a_usd = pd.DataFrame({c: usd_por[info.loc[c, "moneda"]] / float(info.loc[c, "divisor"]) for c in cols},
                         index=cal)
    a_clp = a_usd.mul(usdclp, axis=0)
    return Panel(apertura[cols], cierre[cols], cl_ok[cols], volumen[cols], a_clp, a_usd, usdclp)


def validar(p: Panel, instr: pd.DataFrame):
    """Corta la corrida si los datos del ultimo dia estan incompletos o raros. Mejor no anotar
    nada que anotar para siempre una senal o un resultado calculado con datos malos."""
    ult = p.cierre.index[-1]
    eeuu = [t for t in instr.loc[instr["moneda"] == "USD", "ticker"] if t in p.cierre_bruto]
    cobertura = p.cierre_bruto.loc[ult, eeuu].notna().mean() if eeuu else 0
    esperados = (instr["moneda"] == "USD").sum()
    if len(eeuu) < 0.90 * esperados or cobertura < 0.90:
        raise SystemExit(f"Descarga incompleta: {len(eeuu)}/{esperados} de EE.UU., "
                         f"{cobertura:.0%} con cierre el {ult.date()}. No se registra nada hoy.")
    clp = p.usdclp.dropna()
    if not np.isfinite(p.usdclp.iloc[-1]) or len(clp) < 2:
        raise SystemExit("Falta el dolar (CLP=X). No se registra nada hoy.")
    salto = abs(clp.iloc[-1] / clp.iloc[-2] - 1)
    if salto > 0.04:
        raise SystemExit(f"El dolar salto {salto:.1%} en un dia: dato sospechoso, no se registra nada.")
    faltan_fx = [c for c in p.a_clp.columns if not np.isfinite(p.a_clp.at[ult, c])]
    if faltan_fx:
        raise SystemExit(f"Falta tipo de cambio para {len(faltan_fx)} instrumentos (ej. {faltan_fx[:3]}).")


def sintetico(instr: pd.DataFrame, dias=780, semilla=7) -> Panel:
    """Datos falsos con la misma forma que los reales, para probar sin internet."""
    rng = np.random.default_rng(semilla)
    cal = pd.bdate_range(end="2026-12-03", periods=dias)
    n = len(instr)
    drift = rng.normal(0.0003, 0.0004, n)
    vol = rng.uniform(0.01, 0.03, n)
    ret = rng.normal(drift, vol, (dias, n))
    # algunas "olas": saltos con volumen alto que a veces siguen subiendo
    saltos = rng.random((dias, n)) < 0.004
    ret[saltos] += rng.uniform(0.03, 0.08, saltos.sum())
    sigue = np.roll(saltos, 1, axis=0) & (rng.random((dias, n)) < 0.5)
    ret[sigue] += 0.01
    px = 50 * np.exp(np.cumsum(ret, axis=0))
    gap = rng.normal(0.0004, 0.004, (dias, n))         # salto nocturno: abre distinto a como cerro
    ap = np.roll(px, 1, axis=0) * np.exp(gap)
    ap[0] = px[0]
    base_v = rng.uniform(2e5, 5e6, n)
    vv = base_v * rng.lognormal(0, 0.3, (dias, n)) * np.where(saltos, 3.0, 1.0)
    cols = instr["ticker"].tolist()
    op = pd.DataFrame(ap, index=cal, columns=cols)
    cl = pd.DataFrame(px, index=cal, columns=cols)
    vo = pd.DataFrame(vv, index=cal, columns=cols)
    europa = instr.loc[instr["moneda"] != "USD", "ticker"]
    feriados = rng.choice(dias, 12, replace=False)
    cl.iloc[feriados, cl.columns.get_indexer(europa)] = np.nan
    op.iloc[feriados, op.columns.get_indexer(europa)] = np.nan
    fx = {}
    for m in set(instr["moneda"]) | {"CLP"}:
        if m == "USD":
            continue
        tk, inv = fx_yahoo(m)
        nivel = {"CLP": 930, "EUR": 1.08, "GBP": 1.27, "CHF": 0.88, "SEK": 10.5, "DKK": 6.9, "NOK": 10.8,
                 "JPY": 150, "HKD": 7.8, "KRW": 1380, "TWD": 32, "INR": 84}.get(m, 5.0)
        fx[tk] = nivel * np.exp(np.cumsum(rng.normal(0, 0.005, dias)))
    return armar_panel(instr, op, cl, vo, pd.DataFrame(fx, index=cal), "SPY")


def proximos_resultados(tickers, dias=45):
    """Proxima fecha de publicacion de resultados de cada empresa (Yahoo). Las empresas pueden
    moverse mucho ese dia (±5-10%). Solo para unas pocas decenas de acciones."""
    import yfinance as yf
    hoy = pd.Timestamp.today().normalize()
    out = {}
    for t in tickers:
        try:
            cal = yf.Ticker(t).calendar or {}
            fechas = cal.get("Earnings Date") if isinstance(cal, dict) else None
            fechas = [pd.Timestamp(x) for x in (fechas or [])]
            fut = [x for x in fechas if hoy <= x <= hoy + pd.Timedelta(days=dias)]
            if fut:
                out[t] = min(fut).strftime("%Y-%m-%d")
        except Exception:
            continue
    return out
