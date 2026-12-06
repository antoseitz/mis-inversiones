"""Acciones 'en tendencia' segun lo que la gente mira y comenta.
- Yahoo trending: las mas buscadas en Yahoo Finanzas por region (EE.UU., Reino Unido, Alemania,
  Francia, Japon, Hong Kong, India, Taiwan...). Cubre todos tus mercados.
- ApeWisdom: menciones en Reddit (r/wallstreetbets, r/stocks) en 24 h. Solo EE.UU.
- StockTwits: simbolos en tendencia. Solo EE.UU.
Si una fuente no responde, se mantiene lo ultimo que habia. Nunca se usa para comprar por si solo:
sirve para saber de que se habla y para avisar cuando algo esta "muy comentado" y ya subio
(riesgo de devolverse).
"""
import json
import time
import urllib.request
from datetime import datetime, timezone

REGIONES = {"US": "EE.UU.", "GB": "Reino Unido", "DE": "Alemania", "FR": "Francia", "ES": "España", "IT": "Italia",
            "JP": "Japón", "HK": "Hong Kong", "IN": "India", "TW": "Taiwán", "KR": "Corea", "SG": "Singapur"}


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (mis-inversiones)", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def obtener(previo=None):
    prev = previo or {}
    out = {"hora": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"), "fuentes": [], "yahoo": {}, "reddit": {}, "stocktwits": []}
    for reg, nombre in REGIONES.items():
        try:
            j = _get(f"https://query1.finance.yahoo.com/v1/finance/trending/{reg}?count=25")
            q = [x["symbol"] for x in j["finance"]["result"][0]["quotes"] if x.get("symbol")]
            if q:
                out["yahoo"][nombre] = q
        except Exception as e:
            if nombre in (prev.get("yahoo") or {}):
                out["yahoo"][nombre] = prev["yahoo"][nombre]
        time.sleep(0.5)
    if out["yahoo"]:
        out["fuentes"].append("Yahoo (más buscadas por región)")
    try:
        for pag in (1, 2):
            j = _get(f"https://apewisdom.io/api/v1.0/filter/all-stocks/page/{pag}")
            for x in j.get("results", []):
                sym = str(x.get("ticker", "")).upper().replace(".", "-")
                if sym:
                    out["reddit"][sym] = {"m": int(x.get("mentions") or 0), "m24": int(x.get("mentions_24h_ago") or 0),
                                          "rank": int(x.get("rank") or 999)}
        out["fuentes"].append("Reddit vía ApeWisdom")
    except Exception as e:
        print(f"  ApeWisdom no disponible: {e.__class__.__name__}")
        out["reddit"] = prev.get("reddit") or {}
    try:
        j = _get("https://api.stocktwits.com/api/2/trending/symbols.json")
        out["stocktwits"] = [str(x.get("symbol", "")).upper().replace(".", "-") for x in j.get("symbols", []) if x.get("symbol")]
        out["fuentes"].append("StockTwits")
    except Exception as e:
        print(f"  StockTwits no disponible: {e.__class__.__name__}")
        out["stocktwits"] = prev.get("stocktwits") or []
    return out


def sintetico(tickers):
    import random
    random.seed(1)
    t = [x for x in tickers if "." not in x][:60]
    return {"hora": "prueba", "fuentes": ["prueba"], "yahoo": {"EE.UU.": t[:25], "Japón": ["7203.T", "6758.T", "7974.T"]},
            "reddit": {x: {"m": random.randint(5, 400), "m24": random.randint(5, 300), "rank": i + 1} for i, x in enumerate(t[:40])},
            "stocktwits": t[10:35]}
