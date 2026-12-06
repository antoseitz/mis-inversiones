"""Modulo del dolar (USD/CLP): VARX con incertidumbre (DEPUC) y cobre, bandas GARCH y GARCH-X,
y un marcador permanente contra la caminata aleatoria ("el dolar de mañana = el de hoy").

Por que importa: todo se mide en pesos. Si el dolar baja 5%, una accion de EE.UU. que no se movio
te hace perder 5%.
"""
from datetime import datetime, timezone

import warnings

import numpy as np
import pandas as pd
from scipy import optimize, stats

from motor import bcch, registro

warnings.filterwarnings("ignore")

F_REG = registro.RAIZ / "registro" / "dolar.csv"
COLS = ["fecha", "h", "base", "varx", "lo80", "hi80", "origen", "registrado_utc", "modelo"]
# El dolar observado de un dia es el promedio de las operaciones del dia habil ANTERIOR: cuando
# corre el proceso, el de mañana ya esta practicamente determinado. Por eso no se mide a 1 dia.
HS = [5, 20]
MIN_N_VIVO = 30
_FUENTE = ""
Z80 = 1.2816


# ---------------------------------------------------------------- datos
def obtener(p=None, local=None):
    """DataFrame diario con tc (dolar observado) y, si hay: tasa10, depuc, cobre."""
    fuentes = {}
    if local is not None:
        d = pd.read_stata(local).set_index("fecha")[["tc", "tasa10", "depuc"]]
        return d.dropna(), {"tc": "archivo local", "tasa10": "archivo local", "depuc": "archivo local"}
    if bcch.hay_credenciales():
        try:
            return _desde_bcch(fuentes)
        except Exception as e:
            print(f"  BCCh fallo ({e}); uso Yahoo para el dolar")
            fuentes["aviso"] = f"La API del Banco Central fallo: {e}"
    if p is None:
        raise RuntimeError("sin credenciales del BCCh ni precios")
    d = pd.DataFrame({"tc": p.usdclp})
    fuentes["tc"] = "Yahoo CLP=X (sin datos del Banco Central)"
    return d[d["tc"].notna()].dropna(), fuentes


def _desde_bcch(fuentes):
    if True:
        desde = (pd.Timestamp.today() - pd.DateOffset(years=8)).strftime("%Y-%m-%d")
        cols = {"tc": bcch.serie("F073.TCO.PRE.Z.D", desde)}
        fuentes["tc"] = "BCCh F073.TCO.PRE.Z.D (dólar observado)"
        busquedas = {
            # en la BDE se llama "Indice diario de incertidumbre economica" (DEPUC)
            "depuc": [["indice diario", "incertidumbre"], ["incertidumbre", "economica"], ["incertidumbre", "twitter"], ["depuc"]],
            "tasa10": [["bcp", "10 anos"], ["bonos", "banco central", "pesos", "10"]],
            "cobre": [["precio", "cobre"], ["cobre", "bml"], ["cobre", "londres"]],
        }
        for var, grupos in busquedas.items():
            try:
                encontradas = bcch.buscar(grupos)
                if not encontradas:
                    print(f"  BCCh: no encontre serie diaria para {var}")
                    continue
                elegida = encontradas[0]
                s = bcch.serie(elegida["id"], desde)
                if len(s) > 250:
                    cols[var] = s
                    fuentes[var] = f"BCCh {elegida['id']} ({elegida['titulo']})"
            except Exception as e:
                print(f"  BCCh {var}: {e}")
        d = pd.DataFrame(cols)
    d = d[d["tc"].notna()].ffill(limit=5).dropna()
    if len(d) < 300:
        raise RuntimeError(f"solo {len(d)} dias con todas las variables")
    return d, fuentes


# ---------------------------------------------------------------- variables del modelo
def preparar(d: pd.DataFrame) -> pd.DataFrame:
    x = pd.DataFrame(index=d.index)
    x["tc"] = d["tc"]
    x["D_tc"] = d["tc"].diff()
    if "tasa10" in d:
        x["D_tasa"] = d["tasa10"].diff()
    if "depuc" in d:
        x["D_ldepuc_L5"] = np.log(d["depuc"].clip(lower=1e-6)).diff().shift(5)
        x["ldepuc"] = np.log(d["depuc"].clip(lower=1e-6))
        x["D_ldepuc"] = np.log(d["depuc"].clip(lower=1e-6)).diff()
    if "cobre" in d:
        x["D_lcobre_L1"] = np.log(d["cobre"]).diff().shift(1)
        x["D_lcobre"] = np.log(d["cobre"]).diff()
    return x.dropna()


def _cols(x):
    endog = [c for c in ["D_tc", "D_tasa"] if c in x]
    exog = [c for c in ["D_ldepuc_L5", "D_lcobre_L1"] if c in x]
    return endog, exog


def ajustar(x, p):
    from statsmodels.tsa.api import VAR
    from statsmodels.tsa.ar_model import AutoReg
    endog, exog = _cols(x)
    if len(endog) >= 2:
        return VAR(x[endog].to_numpy(), exog=x[exog].to_numpy() if exog else None).fit(p)
    # sin indice de fechas: con fechas irregulares (feriados) statsmodels no sabe pronosticar
    return AutoReg(x["D_tc"].to_numpy(), lags=p, exog=x[exog].to_numpy() if exog else None).fit()


def exog_conocidas(x, h):
    """Valores futuros de las exogenas que YA se conocen por estar rezagadas: la DEPUC entra con 5
    dias de rezago (los proximos 5 dias usan la DEPUC de los ultimos 5) y el cobre con 1. El resto,
    que todavia no se conoce, se deja en 0 (sin cambio)."""
    _, exog = _cols(x)
    fut = np.zeros((h, len(exog)))
    if "D_ldepuc_L5" in exog:
        j = exog.index("D_ldepuc_L5")
        for k in range(min(5, h)):
            fut[k, j] = x["D_ldepuc"].iloc[-5 + k]
    if "D_lcobre_L1" in exog:
        fut[0, exog.index("D_lcobre_L1")] = x["D_lcobre"].iloc[-1]
    return fut


def pronostico(m, x, p, h, exog_fut=None):
    """Nivel del dolar para los proximos h dias, usando lo que ya se sabe de las exogenas."""
    endog, exog = _cols(x)
    if exog_fut is None and exog:
        exog_fut = exog_conocidas(x, h)
    if len(endog) >= 2:
        f = m.forecast(x[endog].to_numpy()[-p:], steps=h, exog_future=exog_fut)[:, 0]
    else:
        f = np.asarray(m.forecast(h, exog=exog_fut) if exog else m.forecast(h))
    return x["tc"].iloc[-1] + np.cumsum(f)


def elegir_p(x):
    from statsmodels.tsa.api import VAR
    endog, exog = _cols(x)
    if len(endog) < 2:
        return 5
    sel = VAR(x[endog].to_numpy(), exog=x[exog].to_numpy() if exog else None).select_order(10)
    return int(min(max(sel.aic, 1), 8))


# ---------------------------------------------------------------- GARCH y GARCH-X
def garch(r):
    from arch import arch_model
    return arch_model(r, mean="Constant", vol="GARCH", p=1, q=1, dist="normal").fit(disp="off")


def bandas(gm, h):
    v = gm.forecast(horizon=max(h, 1), reindex=False).variance.to_numpy()[-1]
    return np.sqrt(np.cumsum(v)) / 100        # desviacion de la variacion logaritmica acumulada


def garch_x(e, z):
    """sigma2_t = w + a*e_{t-1}^2 + b*sigma2_{t-1} + g*z_{t-1}   (z >= 0: nivel de incertidumbre).
    Compara con g = 0 (GARCH comun) con razon de verosimilitud."""
    e, z = np.asarray(e, float), np.asarray(z, float)
    n, v0 = len(e), e.var()

    def nll(th, con_x=True):
        w, a, b = th[:3]
        g = th[3] if con_x else 0.0
        s2 = np.empty(n)
        s2[0] = v0
        e2 = e ** 2
        for t in range(1, n):
            s2[t] = w + a * e2[t - 1] + b * s2[t - 1] + g * z[t - 1]
            if s2[t] <= 1e-10:
                return 1e12
        return 0.5 * np.sum(np.log(2 * np.pi) + np.log(s2) + e2 / s2)

    cons = [{"type": "ineq", "fun": lambda th: 0.999 - th[1] - th[2]}]
    r0 = optimize.minimize(lambda th: nll(th, False), [v0 * 0.05, 0.08, 0.9], method="SLSQP",
                           bounds=[(1e-8, None), (0, 1), (0, 1)], constraints=cons)
    r1 = optimize.minimize(lambda th: nll(th, True), list(r0.x) + [0.0], method="SLSQP",
                           bounds=[(1e-8, None), (0, 1), (0, 1), (0, None)], constraints=cons)
    lr = max(0.0, 2 * (r0.fun - r1.fun))
    pval = 0.5 * stats.chi2.sf(lr, 1) if lr > 0 else 1.0   # g en el borde (g>=0): mezcla 50:50
    return {"gamma": float(r1.x[3]), "alfa": float(r1.x[1]), "beta": float(r1.x[2]),
            "lr": float(lr), "p": float(pval), "mejora": bool(pval < 0.05)}


# ---------------------------------------------------------------- marcador
def leer_reg():
    if F_REG.exists() and F_REG.stat().st_size > 0:
        return pd.read_csv(F_REG)
    return pd.DataFrame(columns=COLS)


def firma(x):
    endog, exog = _cols(x)
    return "+".join(endog + exog) + (f"|{_FUENTE}" if _FUENTE else "")


def un_pronostico(x, p, fecha, origen):
    m = ajustar(x, p)
    niv = pronostico(m, x, p, max(HS))
    gm = garch(100 * np.log(x["tc"]).diff().dropna())
    sd = bandas(gm, max(HS))
    base = x["tc"].iloc[-1]
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    return [{"fecha": fecha.strftime("%Y-%m-%d"), "h": h, "base": base, "varx": niv[h - 1],
             "lo80": niv[h - 1] * np.exp(-Z80 * sd[h - 1]), "hi80": niv[h - 1] * np.exp(Z80 * sd[h - 1]),
             "origen": origen, "registrado_utc": ahora, "modelo": firma(x)} for h in HS]


def evaluar(reg, x):
    if reg.empty:
        return {}
    pos = {d.strftime("%Y-%m-%d"): i for i, d in enumerate(x.index)}
    tc = x["tc"].to_numpy()
    filas = []
    for r in reg.itertuples(index=False):
        if int(r.h) not in HS:
            continue
        i = pos.get(r.fecha)
        if i is None or i + r.h >= len(tc):
            continue
        real = tc[i + r.h]
        filas.append({"h": r.h, "origen": r.origen, "e_varx": r.varx - real, "e_rw": r.base - real,
                      "dir": np.sign(r.varx - r.base) == np.sign(real - r.base) if real != r.base else np.nan,
                      "dentro": r.lo80 <= real <= r.hi80})
    if not filas:
        return {}
    e = pd.DataFrame(filas)
    rmse = lambda s: float(np.sqrt(np.mean(np.square(s))))
    out = {}
    for (org, h), g in list(e.groupby(["origen", "h"])) + [(("todas", h), g) for h, g in e.groupby("h")]:
        out.setdefault(org, {})[str(h)] = {
            "n": len(g), "rmse_varx": rmse(g["e_varx"]), "rmse_rw": rmse(g["e_rw"]),
            "ratio": rmse(g["e_varx"]) / rmse(g["e_rw"]) if rmse(g["e_rw"]) > 0 else None,
            "pct_mas_cerca": float((g["e_varx"].abs() < g["e_rw"].abs()).mean()),
            "direccion": float(g["dir"].dropna().mean()) if g["dir"].notna().any() else None,
            "cobertura80": float(g["dentro"].mean()),
            "dm_p": diebold_mariano(g["e_varx"].to_numpy(), g["e_rw"].to_numpy(), h)}
    return out


def diebold_mariano(e1, e2, h):
    """Prueba de Diebold-Mariano (una cola): ¿el error cuadratico del modelo es MENOR que el de la
    caminata aleatoria? p chico = el modelo es mejor de verdad. Varianza con Newey-West porque los
    pronosticos se traslapan."""
    d = np.square(e1) - np.square(e2)
    n = len(d)
    if n < 10:
        return None
    dc = d - d.mean()
    L = max(1, int(np.ceil(h / 5)))
    v = dc @ dc / n
    for k in range(1, L + 1):
        v += 2 * (1 - k / (L + 1)) * (dc[k:] @ dc[:-k]) / n
    if v <= 0:
        return None
    return float(stats.norm.cdf(d.mean() / np.sqrt(v / n)))


# ---------------------------------------------------------------- todo junto
ULTIMAS_FUENTES = {}


def correr(p_panel=None, local=None, retro_pasos=60):
    global _FUENTE
    d, fuentes = obtener(p_panel, local)
    _FUENTE = "BCCh" if "BCCh" in fuentes.get("tc", "") else ("local" if local else "Yahoo")
    ULTIMAS_FUENTES.clear()
    ULTIMAS_FUENTES.update(fuentes)
    x = preparar(d)
    endog, exog = _cols(x)
    p = elegir_p(x)
    print(f"Dolar: {len(x)} dias ({x.index[0].date()} a {x.index[-1].date()}), variables {endog}+{exog}, rezagos {p}")
    reg_todo = leer_reg()
    if "modelo" not in reg_todo:
        reg_todo["modelo"] = ""
    reg = reg_todo[reg_todo["modelo"] == firma(x)]   # el marcador es de ESTE modelo (con sus variables)
    nuevas = []
    if reg.empty:   # primera vez de este modelo: pronosticos hacia atras, cada 5 dias, con datos solo hasta ese dia
        i0 = len(x) - 1 - 5 * retro_pasos
        p_retro = elegir_p(x.iloc[: i0 + 1])      # rezagos elegidos sin mirar el periodo de prueba
        for i in range(i0, len(x) - 1, 5):
            nuevas += un_pronostico(x.iloc[: i + 1], p_retro, x.index[i], "retro")
    ult = x.index[-1]
    if reg.empty or ult.strftime("%Y-%m-%d") > str(reg["fecha"].max()):
        nuevas += un_pronostico(x, p, ult, "vivo")
    if nuevas:
        nv = pd.DataFrame(nuevas, columns=COLS)
        if F_REG.exists() and F_REG.stat().st_size > 0 and "modelo" not in open(F_REG, encoding="utf-8").readline():
            antiguo = leer_reg()
            antiguo["modelo"] = "D_tc"
            antiguo[COLS].to_csv(F_REG, index=False, float_format="%.6g")
        registro.agregar(F_REG, nv, COLS)
        reg = leer_reg()
        reg = reg[reg["modelo"] == firma(x)]

    m = ajustar(x, p)
    niv = pronostico(m, x, p, max(HS))
    r = 100 * np.log(x["tc"]).diff().dropna()
    gm = garch(r)
    sd = bandas(gm, max(HS))
    om, al, be = (float(gm.params[k]) for k in ("omega", "alpha[1]", "beta[1]"))
    vol_hoy = float(np.sqrt(gm.conditional_volatility.iloc[-1] ** 2 * 252)) / 100
    vol_larga = float(np.sqrt(om / max(1 - al - be, 1e-6) * 252)) / 100 if al + be < 1 else None

    # efectos: diferencia entre pronostico con y sin un shock en cada exogena
    efectos = {}
    if exog and len(endog) >= 2:
        H = 10
        conocidas = exog_conocidas(x, H)
        base_f = pronostico(m, x, p, H, conocidas)
        for k, (col, shock, nombre) in enumerate([("D_ldepuc_L5", np.log(1.10), "depuc_sube_10"),
                                                  ("D_lcobre_L1", np.log(0.90), "cobre_baja_10")]):
            if col not in exog:
                continue
            j = exog.index(col)
            ef = conocidas.copy()       # shock mañana: la DEPUC entra 5 dias despues, el cobre 1
            ef[5 if col == "D_ldepuc_L5" else 1, j] += shock
            efectos[nombre] = float(pronostico(m, x, p, H, ef)[-1] - base_f[-1])
    coefs = {}
    try:
        if len(endog) >= 2:   # VAR de statsmodels: const, exogenas, L1.y1, L1.y2, ..., Lp.yk
            par, pv = np.asarray(m.params)[:, 0], np.asarray(m.pvalues)[:, 0]
            nombres = ["const"] + exog + [f"L{l}.{e}" for l in range(1, p + 1) for e in endog]
        else:
            par, pv = np.asarray(m.params), np.asarray(m.pvalues)
            nombres = ["const"] + [f"L{l}.D_tc" for l in range(1, p + 1)] + exog
        for k, c, pp in zip(nombres, par, pv):
            if k in exog or k.startswith("L1."):
                coefs[k] = {"coef": float(c), "p": float(pp)}
    except Exception as ex:
        print(f"  coeficientes: {ex}")
    gx = None
    if "ldepuc" in x:
        z = x["ldepuc"].reindex(r.index).ffill()
        z = (z - z.min()).to_numpy()
        e = (r - r.mean()).to_numpy()
        try:
            gx = garch_x(e[-1500:], z[-1500:])
        except Exception as ex:
            print(f"  GARCH-X: {ex}")

    perfil = None
    if "D_ldepuc" in x:
        try:
            perfil = perfil_depuc(x)
        except Exception as ex:
            print(f"  perfil DEPUC: {ex}")
    tc = x["tc"]
    return {
        "perfil_depuc": perfil,
        "fecha": ult, "tc": float(tc.iloc[-1]), "fuentes": fuentes, "rezagos": p, "modelo": firma(x),
        "variables": {"endogenas": endog, "exogenas": exog},
        "r1m": float(tc.iloc[-1] / tc.iloc[-22] - 1) if len(tc) > 22 else None,
        "impulsos": impulsos(d, x, m, p),
        "pronostico": [{"h": h, "varx": float(niv[h - 1]),
                        "lo80": float(niv[h - 1] * np.exp(-Z80 * sd[h - 1])),
                        "hi80": float(niv[h - 1] * np.exp(Z80 * sd[h - 1]))} for h in HS],
        "garch": {"vol_hoy": vol_hoy, "vol_larga": vol_larga, "alfa": al, "beta": be},
        "garch_x": gx, "efectos": efectos, "coeficientes": coefs,
        "marcador": evaluar(reg, x),
        "serie": [{"f": i.strftime("%Y-%m-%d"), "tc": float(v)} for i, v in tc.iloc[-260:].items()],
    }


def perfil_depuc(x, max_lag=30):
    """¿Cuantos dias despues de que sube la incertidumbre (DEPUC) se mueve el dolar?
    Regresion del cambio diario del dolar sobre la DEPUC rezagada 0..30 dias (todas juntas), con 5
    rezagos del dolar y de la tasa como control y errores robustos (Newey-West)."""
    import statsmodels.api as sm
    cols = {f"tc{l}": x["D_tc"].shift(l) for l in range(1, 6)}
    if "D_tasa" in x:
        cols.update({f"ta{l}": x["D_tasa"].shift(l) for l in range(1, 6)})
    cols.update({f"d{k}": x["D_ldepuc"].shift(k) for k in range(0, max_lag + 1)})
    dd = pd.concat([x["D_tc"], pd.DataFrame(cols)], axis=1).dropna()
    m = sm.OLS(dd["D_tc"], sm.add_constant(dd.drop(columns="D_tc"))).fit(cov_type="HAC", cov_kwds={"maxlags": 5})
    lags = [{"k": k, "efecto": float(m.params[f"d{k}"] * np.log(1.10)), "p": float(m.pvalues[f"d{k}"])}
            for k in range(0, max_lag + 1)]

    def suma(a, b):
        R = np.zeros((1, len(m.params)))
        for k in range(a, b + 1):
            R[0, list(m.params.index).index(f"d{k}")] = 1
        t = m.t_test(R)
        return {"desde": a, "hasta": b, "efecto": float(np.ravel(t.effect)[0] * np.log(1.10)), "p": float(np.ravel(t.pvalue)[0])}
    tramos = [suma(0, 0), suma(1, 4), suma(5, 5), suma(6, 10), suma(11, 20), suma(21, max_lag), suma(0, max_lag)]
    return {"lags": lags, "tramos": tramos, "n": int(len(dd))}


def impulsos(d, x, m, p):
    """Que paso en la ultima semana con cada variable y hacia donde empuja al dolar segun el modelo
    (diferencia entre el pronostico a 20 dias con las exogenas conocidas y con exogenas en cero)."""
    out = {}
    try:
        n = len(d)
        for var, nombre in (("depuc", "incertidumbre (DEPUC)"), ("tasa10", "tasa a 10 años"), ("cobre", "cobre")):
            if var in d and n > 6:
                a, b = float(d[var].iloc[-6]), float(d[var].iloc[-1])
                out[var] = {"nombre": nombre, "antes": a, "ahora": b,
                            "cambio": (b / a - 1) if var != "tasa10" else (b - a)}
        _, exog = _cols(x)
        if exog:
            H = 20
            con = pronostico(m, x, p, H, exog_conocidas(x, H))[-1]
            sin = pronostico(m, x, p, H, np.zeros((H, len(exog))))[-1]
            out["empuje_exogenas_20d"] = float(con - sin)
        # tendencia propia: lo que aporta la inercia del dolar y la tasa (pronostico con exogenas 0 menos nivel actual)
        H = 20
        out["empuje_inercia_20d"] = float(pronostico(m, x, p, H, np.zeros((H, len(exog))) if exog else None)[-1] - x["tc"].iloc[-1])
    except Exception as e:
        out["error"] = e.__class__.__name__
    return out
