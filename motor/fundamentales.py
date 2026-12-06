"""Fundamentales y analistas (Yahoo) para las acciones candidatas del dia: crecimiento de ventas y
utilidades, recomendacion de analistas, precio objetivo y fecha de resultados. Se guardan en un
cache (docs/datos/fundamentales.json) y se renuevan cada 7 dias por accion, maximo N por corrida."""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

MAX_POR_CORRIDA = 250
DIAS_CACHE = 7


def cargar(f: Path) -> dict:
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except Exception:
        return {}


def actualizar(f: Path, tickers, sintetico=False) -> dict:
    cache = cargar(f)
    hoy = pd.Timestamp.today().normalize()
    pendientes = [t for t in tickers if t not in cache or
                  (hoy - pd.Timestamp(cache[t].get("fecha", "2000-01-01"))).days >= DIAS_CACHE][:MAX_POR_CORRIDA]
    if sintetico:
        import random
        random.seed(2)
        for t in pendientes:
            cache[t] = {"fecha": hoy.strftime("%Y-%m-%d"), "ventas": random.uniform(-10, 40), "utilidad": random.uniform(-30, 80),
                        "reco": random.uniform(1.5, 3.5), "n_analistas": random.randint(0, 20), "upside": random.uniform(-10, 30),
                        "resultados": None, "margen": random.uniform(0, 30)}
    else:
        import yfinance as yf
        for i, t in enumerate(pendientes):
            try:
                x = yf.Ticker(t).info or {}
                px, tgt = x.get("currentPrice") or x.get("regularMarketPrice"), x.get("targetMeanPrice")
                ets = x.get("earningsTimestamp") or x.get("earningsTimestampStart")
                cache[t] = {"fecha": hoy.strftime("%Y-%m-%d"),
                            "ventas": x["revenueGrowth"] * 100 if x.get("revenueGrowth") is not None else None,
                            "utilidad": x["earningsGrowth"] * 100 if x.get("earningsGrowth") is not None else None,
                            "margen": x["profitMargins"] * 100 if x.get("profitMargins") is not None else None,
                            "reco": x.get("recommendationMean"), "n_analistas": x.get("numberOfAnalystOpinions"),
                            "upside": (tgt / px - 1) * 100 if tgt and px else None,
                            "resultados": datetime.fromtimestamp(ets, timezone.utc).strftime("%Y-%m-%d") if ets else None}
            except Exception as e:
                cache[t] = {"fecha": hoy.strftime("%Y-%m-%d"), "error": e.__class__.__name__}
            if i % 25 == 24:
                time.sleep(2)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    print(f"Fundamentales: {len(pendientes)} actualizados, {len(cache)} en cache")
    return cache


def puntos(fund: dict) -> tuple:
    """Puntos extra y razones/alertas segun la Mesa."""
    pts, razones, alertas = 0.0, [], []
    if not fund or fund.get("error"):
        return pts, razones, alertas
    v, u = fund.get("ventas"), fund.get("utilidad")
    if v is not None or u is not None:
        if (v or 0) >= 10 or (u or 0) >= 15:
            pts += 1; razones.append(f"Resultados: ventas {v:+.0f}% y utilidad {u:+.0f}% vs el año anterior" if v is not None and u is not None
                                     else f"Resultados creciendo (ventas {v:+.0f}%)" if v is not None else f"Utilidad {u:+.0f}% vs el año anterior")
        elif (v or 0) < 0 and (u or 0) < 0:
            pts -= 1; alertas.append(f"Resultados débiles: ventas {v:+.0f}%, utilidad {u:+.0f}%")
    rm, n = fund.get("reco"), fund.get("n_analistas") or 0
    if rm is not None and n >= 3:
        txt = "compra fuerte" if rm <= 1.5 else "compra" if rm <= 2.2 else "mantener" if rm < 3.5 else "venta"
        if rm <= 2.2:
            pts += 1; razones.append(f"Analistas: {txt} ({n} analistas)" + (f", precio objetivo {fund['upside']:+.0f}%" if fund.get("upside") is not None else ""))
        elif rm >= 3.5:
            pts -= 1; alertas.append(f"Analistas negativos ({txt}, {n})")
    up = fund.get("upside")
    if up is not None and n >= 3:
        if up >= 15:
            pts += 0.5
        elif up <= -5:
            pts -= 0.5; alertas.append(f"Ya está sobre el precio objetivo de los analistas ({up:+.0f}%)")
    if fund.get("resultados"):
        d = (pd.Timestamp(fund["resultados"]) - pd.Timestamp.today().normalize()).days
        if 0 <= d <= 3:
            pts -= 0.5; alertas.append(f"Reporta resultados en {'hoy' if d == 0 else str(d) + ' día' + ('s' if d > 1 else '')}: puede moverse ±10% para cualquier lado")
    return pts, razones, alertas
