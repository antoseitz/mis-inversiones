"""Modelos de series de tiempo para el mapa de mercados.

1. GARCH(1,1) por instrumento: volatilidad pronosticada para los proximos ~3 meses.
   Se usa para repartir la plata (menos en lo mas volatil) y para el "rango esperado".
2. VARX de contagio: retorno de cada bolsa al dia siguiente explicado por lo que hizo Nueva York
   el dia anterior (exogena: la causalidad va de EE.UU. hacia el resto) y por su propio rezago.
   Con prueba fuera de muestra: ¿acierta la direccion mas que "siempre sube"?
3. DCC-GARCH: correlaciones que cambian en el tiempo entre mercados (ETFs en USD, mismo horario).
"""
import warnings

import numpy as np
import pandas as pd
from scipy import optimize

warnings.filterwarnings("ignore")

INDICES = {
    "^GSPC": "EE.UU. (S&P 500)", "^N225": "Japón (Nikkei)", "^KS11": "Corea (KOSPI)",
    "^TWII": "Taiwán (TAIEX)", "^HSI": "Hong Kong (Hang Seng)", "^BSESN": "India (Sensex)",
    "^STOXX50E": "Europa (Euro Stoxx 50)", "^IPSA": "Chile (IPSA)",
}
ETF_DCC = ["SPY", "VGK", "EWJ", "EWY", "EWT", "FXI", "INDA", "EWZ", "ECH", "GLD", "TLT"]
DIAS_GARCH = 750


# ------------------------------------------------------------------ 1. GARCH por instrumento
def garch_vol(cierre: pd.DataFrame, horizonte=60) -> pd.DataFrame:
    """Volatilidad anual pronosticada (promedio de los proximos `horizonte` dias), la actual y la
    de largo plazo, por instrumento. Si el modelo no converge, queda NaN (se usa la historica)."""
    from arch import arch_model
    filas = {}
    r_all = 100 * np.log(cierre).diff()
    for t in cierre.columns:
        r = r_all[t].dropna().iloc[-DIAS_GARCH:]
        r = r[r != 0] if (r == 0).mean() > 0.2 else r     # muchos dias sin movimiento (feriados rellenados)
        if len(r) < 250:
            continue
        try:
            m = arch_model(r.clip(-25, 25), mean="Constant", vol="GARCH", p=1, q=1, dist="normal").fit(
                disp="off", options={"maxiter": 200})
            a, b, w = m.params["alpha[1]"], m.params["beta[1]"], m.params["omega"]
            if not (0 <= a + b < 0.9999):
                continue
            v = m.forecast(horizon=horizonte, reindex=False).variance.to_numpy()[-1]
            filas[t] = {"vol_3m": float(np.sqrt(v.mean() * 252) / 100),
                        "vol_hoy": float(m.conditional_volatility.iloc[-1] * np.sqrt(252) / 100),
                        "vol_larga": float(np.sqrt(w / (1 - a - b) * 252) / 100),
                        "persistencia": float(a + b)}
        except Exception:
            continue
    return pd.DataFrame(filas).T


# ------------------------------------------------------------------ 2. VARX de contagio
def contagio(idx: pd.DataFrame, origen="^GSPC") -> dict:
    """Para cada bolsa: r_t = c + a*r_{t-1} + b*NY_{ultimo dia antes de t} + e.
    Es la ecuacion de un VARX(1) con Nueva York como exogena."""
    import statsmodels.api as sm
    out = {}
    us = np.log(idx[origen].dropna()).diff().dropna() * 100
    if len(us) < 300:
        raise ValueError(f"sin datos suficientes de {origen} ({len(us)} dias)")
    for t in idx.columns:
        if t == origen:
            continue
        try:
            r = _contagio_uno(idx, t, us)
        except Exception as e:
            print(f"  contagio {t}: {e.__class__.__name__}")
            continue
        if r:
            out[t] = r
    return out


def _contagio_uno(idx, t, us):
    import statsmodels.api as sm
    if True:
        y = np.log(idx[t].dropna()).diff().dropna() * 100
        if len(y) < 300:
            return None
        # NY del dia habil anterior (Asia y Europa cierran antes de que abra NY ese mismo dia)
        prev = us.reindex(us.index.union(y.index)).shift(1).ffill(limit=3).reindex(y.index)
        d = pd.DataFrame({"y": y, "y1": y.shift(1), "us": prev}).dropna()
        X = sm.add_constant(d[["y1", "us"]])
        m = sm.OLS(d["y"], X).fit(cov_type="HAC", cov_kwds={"maxlags": 5})
        # prueba fuera de muestra: se estima con datos hasta t-1 (ventana creciente), se predice t
        mitad = len(d) // 2
        aciertos, base, err_m, err_0 = [], [], [], []
        Xv, yv = X.to_numpy(), d["y"].to_numpy()
        for i in range(mitad, len(d), 1):
            beta = np.linalg.lstsq(Xv[:i], yv[:i], rcond=None)[0]
            pr = Xv[i] @ beta
            aciertos.append(np.sign(pr) == np.sign(yv[i]))
            base.append(np.sign(yv[:i].mean()) == np.sign(yv[i]))
            err_m.append((pr - yv[i]) ** 2)
            err_0.append((yv[:i].mean() - yv[i]) ** 2)
        caidas = d.loc[d["us"] <= -1.5, "y"]
        ult_us = float(us.iloc[-1])
        return {
            "nombre": INDICES.get(t, t), "b": float(m.params["us"]), "p": float(m.pvalues["us"]),
            "a": float(m.params["y1"]), "r2": float(m.rsquared), "n": int(len(d)),
            "acierto_direccion": float(np.mean(aciertos)), "acierto_base": float(np.mean(base)),
            "mejora_error": float(1 - np.mean(err_m) / np.mean(err_0)),
            "tras_caida_ny": float(caidas.mean()) if len(caidas) >= 10 else None,
            "n_caidas": int(len(caidas)),
            "pronostico_manana": float(m.params["const"] + m.params["y1"] * d["y"].iloc[-1] + m.params["us"] * ult_us),
            "ny_ultimo": ult_us, "fecha_ny": us.index[-1].strftime("%Y-%m-%d"),
        }


# ------------------------------------------------------------------ 3. DCC-GARCH
def dcc(precios: pd.DataFrame) -> dict:
    from arch import arch_model
    r = (100 * np.log(precios).diff()).dropna().iloc[-DIAS_GARCH:]
    r = r.loc[:, r.std() > 0]
    Z = {}
    for c in r.columns:
        m = arch_model(r[c].clip(-25, 25), mean="Constant", vol="GARCH", p=1, q=1).fit(disp="off")
        Z[c] = m.std_resid
    Z = pd.DataFrame(Z).dropna()
    z = Z.to_numpy()
    T, N = z.shape
    Qbar = np.cov(z.T)

    def correr(a, b, guardar=False):
        Q = Qbar.copy()
        ll = 0.0
        for t in range(T):
            if t > 0:
                Q = (1 - a - b) * Qbar + a * np.outer(z[t - 1], z[t - 1]) + b * Q
            d = 1 / np.sqrt(np.diag(Q))
            R = Q * np.outer(d, d)
            sign, logdet = np.linalg.slogdet(R)
            if sign <= 0:
                return 1e12, None
            ll += logdet + z[t] @ np.linalg.solve(R, z[t]) - z[t] @ z[t]
        return 0.5 * ll, (R if guardar else None)

    res = optimize.minimize(lambda th: correr(*th)[0] if th[0] + th[1] < 0.999 else 1e12, [0.02, 0.95],
                            method="L-BFGS-B", bounds=[(0, 0.3), (0, 0.998)])
    a, b = res.x
    _, R_hoy = correr(a, b, guardar=True)
    d = 1 / np.sqrt(np.diag(Qbar))
    R_prom = Qbar * np.outer(d, d)
    cols = list(Z.columns)
    return {"a": float(a), "b": float(b), "mercados": cols,
            "hoy": np.round(R_hoy, 3).tolist(), "promedio": np.round(R_prom, 3).tolist(),
            "fecha": Z.index[-1].strftime("%Y-%m-%d")}


def sintetico_indices(cal, semilla=3):
    rng = np.random.default_rng(semilla)
    n = len(cal)
    us = rng.normal(0.0004, 0.011, n)
    data = {"^GSPC": 4000 * np.exp(np.cumsum(us))}
    for k, t in enumerate([t for t in INDICES if t != "^GSPC"]):
        b = rng.uniform(0.1, 0.5)
        r = np.r_[0, b * us[:-1]] + rng.normal(0.0002, 0.012, n)
        data[t] = 1000 * np.exp(np.cumsum(r))
    return pd.DataFrame(data, index=cal)


def estudio_shock(sp: pd.Series, umbral=-0.02) -> dict:
    """¿Conviene esperar despues de un dia de caida fuerte? Compara lo que hizo el S&P 500 en los
    dias siguientes a caidas de 2% o mas contra un dia cualquiera (ultimos ~5 años)."""
    sp = sp.dropna()
    r = sp.pct_change()
    out = {"umbral": umbral, "n": int((r <= umbral).sum())}
    for h in (1, 5, 20):
        fut = sp.shift(-h) / sp - 1
        tras = fut[r <= umbral].dropna()
        out[str(h)] = {"tras_caida": float(tras.mean()) if len(tras) else None,
                       "pct_sube": float((tras > 0).mean()) if len(tras) else None,
                       "normal": float(fut.dropna().mean())}
    return out


GRUPOS_BOLSA = {"^N225": (".T",), "^KS11": (".KS", ".KQ"), "^TWII": (".TW",), "^HSI": (".HK",),
                "^BSESN": (".NS", ".BO"), "^STOXX50E": (".DE", ".PA", ".AS", ".MC", ".MI"), "^IPSA": (".SN",)}


def indices_desde_panel(p) -> pd.DataFrame:
    """Respaldo si Yahoo no entrega los indices: el promedio diario de las acciones de cada bolsa
    (solo dias en que esa bolsa opero), y el SPY como Nueva York."""
    cl = p.cierre_bruto
    r = np.log(cl).diff()
    out = {"^GSPC": cl["SPY"]} if "SPY" in cl else {}
    for nombre, sufs in GRUPOS_BOLSA.items():
        cols = [c for c in cl.columns if c.endswith(sufs)]
        if len(cols) < 5:
            continue
        m = r[cols].mean(axis=1, skipna=True)
        abiertos = cl[cols].notna().mean(axis=1) > 0.5          # feriado local: ese dia no cuenta
        m = m.where(abiertos)
        out[nombre] = np.exp(m.fillna(0).cumsum()).where(abiertos)
    return pd.DataFrame(out)
