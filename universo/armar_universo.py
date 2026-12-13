"""Arma universo/instrumentos.csv (~5.000 acciones de todo el mundo):
  S&P 500, 400 y 600 (EE.UU. grandes, medianas y chicas), indices principales de Europa,
  la lista WLS del torneo (Asia, emergentes), grandes empresas curadas y ETFs de paises/sectores.

Uso:  python universo/armar_universo.py          (usa sp500_wikipedia.csv local)
      python universo/armar_universo.py --web    (baja la lista actual del S&P 500 antes)
"""
import csv
import sys
import urllib.request
from pathlib import Path

AQUI = Path(__file__).parent
URL_SP = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"

# Bolsa (codigo Bloomberg de la lista WLS) -> (sufijo Yahoo, moneda, divisor)
BBG2YF = {
    "US": ("", "USD", 1), "UN": ("", "USD", 1), "UW": ("", "USD", 1), "UQ": ("", "USD", 1), "UA": ("", "USD", 1),
    "UR": ("", "USD", 1), "UP": ("", "USD", 1), "UV": ("", "USD", 1),
    "CN": (".TO", "CAD", 1), "CT": (".TO", "CAD", 1), "BZ": (".SA", "BRL", 1), "MM": (".MX", "MXN", 1), "CI": (".SN", "CLP", 1),
    "LN": (".L", "GBP", 100), "GR": (".DE", "EUR", 1), "GY": (".DE", "EUR", 1), "FP": (".PA", "EUR", 1), "NA": (".AS", "EUR", 1),
    "SM": (".MC", "EUR", 1), "IM": (".MI", "EUR", 1), "BB": (".BR", "EUR", 1), "AV": (".VI", "EUR", 1), "PL": (".LS", "EUR", 1),
    "FH": (".HE", "EUR", 1), "ID": (".IR", "EUR", 1), "SW": (".SW", "CHF", 1), "SE": (".SW", "CHF", 1), "SS": (".ST", "SEK", 1),
    "DC": (".CO", "DKK", 1), "NO": (".OL", "NOK", 1), "PW": (".WA", "PLN", 1), "HB": (".BD", "HUF", 1), "TI": (".IS", "TRY", 1),
    "IT": (".TA", "ILS", 100), "AB": (".SR", "SAR", 1), "QD": (".QA", "QAR", 1), "SJ": (".JO", "ZAR", 100),
    "JP": (".T", "JPY", 1), "JT": (".T", "JPY", 1), "KS": (".KS", "KRW", 1), "KQ": (".KQ", "KRW", 1), "TT": (".TW", "TWD", 1),
    "HK": (".HK", "HKD", 1), "C1": (".SS", "CNY", 1), "C2": (".SZ", "CNY", 1), "IN": (".NS", "INR", 1), "IS": (".NS", "INR", 1),
    "IB": (".BO", "INR", 1), "SP": (".SI", "SGD", 1), "TB": (".BK", "THB", 1), "IJ": (".JK", "IDR", 1), "PM": (".PS", "PHP", 1),
    "AU": (".AX", "AUD", 1), "NZ": (".NZ", "NZD", 1), "MK": (".KL", "MYR", 1), "CB": (".CL", "COP", 1),
    "EY": (".CA", "EGP", 1), "VN": (".VN", "VND", 1), "KK": (".KW", "KWD", 1000),
}
# Donde se puede comprar (acciones reales, no CFD). XTB: EE.UU. y 13 bolsas europeas.
# Asia: "XTB?" = confirmar en la app. Vacio = no disponible en XTB ni Fintual (solo para mirar).
XTB_EUROPA = {".L", ".DE", ".PA", ".AS", ".MC", ".MI", ".BR", ".LS", ".SW", ".ST", ".CO", ".OL", ".HE", ".WA"}
ASIA_VERIFICAR = {".T", ".KS", ".KQ", ".TW", ".HK", ".NS", ".BO"}
PAIS = {".TO": "Canadá", ".SA": "Brasil", ".MX": "México", ".SN": "Chile", ".L": "Reino Unido", ".DE": "Alemania",
        ".PA": "Francia", ".AS": "Países Bajos", ".MC": "España", ".MI": "Italia", ".BR": "Bélgica", ".VI": "Austria",
        ".LS": "Portugal", ".HE": "Finlandia", ".IR": "Irlanda", ".SW": "Suiza", ".ST": "Suecia", ".CO": "Dinamarca",
        ".OL": "Noruega", ".WA": "Polonia", ".BD": "Hungría", ".IS": "Turquía", ".TA": "Israel", ".SR": "Arabia Saudita",
        ".QA": "Qatar", ".JO": "Sudáfrica", ".T": "Japón", ".KS": "Corea del Sur", ".KQ": "Corea del Sur", ".TW": "Taiwán",
        ".HK": "Hong Kong", ".SS": "China", ".SZ": "China", ".NS": "India", ".BO": "India", ".SI": "Singapur",
        ".BK": "Tailandia", ".JK": "Indonesia", ".PS": "Filipinas", ".AX": "Australia", ".NZ": "Nueva Zelanda",
        ".KL": "Malasia", ".CL": "Colombia", ".CA": "Egipto", ".VN": "Vietnam", ".KW": "Kuwait"}


def donde_por_sufijo(suf):
    if suf == "":
        return "XTB|Fintual"
    if suf in XTB_EUROPA:
        return "XTB"
    if suf in ASIA_VERIFICAR:
        return "XTB?"
    return ""


def a_yahoo(texto):
    """'000660 KS' -> ('000660.KS', sufijo, moneda, divisor). None si la bolsa no esta en Yahoo."""
    p = texto.upper().replace(" EQUITY", "").split()
    if not p:
        return None
    sym, ex = p[0], (p[1] if len(p) > 1 else "US")
    if ex not in BBG2YF:
        return None
    suf, mon, div = BBG2YF[ex]
    if ex == "HK" and sym.isdigit():
        sym = sym.zfill(4)
    if ex in ("SS", "DC", "NO", "FH") and len(sym) >= 4 and sym[-1] in "AB" and not sym.isdigit():
        sym = sym[:-1] + "-" + sym[-1]          # ERICB -> ERIC-B (clases de acciones nordicas)
    return sym.replace("/", "-").replace(".", "-") + suf, suf, mon, div


# Indices de Wikipedia: (archivo cache, url, sufijo, moneda, divisor, columnas posibles del ticker)
WIKI = [
    ("sp400.csv", "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies", "", "USD", 1, ["Symbol", "Ticker symbol", "Ticker"]),
    ("sp600.csv", "https://en.wikipedia.org/wiki/List_of_S%26P_600_companies", "", "USD", 1, ["Symbol", "Ticker symbol", "Ticker"]),
    ("ftse100.csv", "https://en.wikipedia.org/wiki/FTSE_100_Index", ".L", "GBP", 100, ["Ticker", "EPIC"]),
    ("ftse250.csv", "https://en.wikipedia.org/wiki/FTSE_250_Index", ".L", "GBP", 100, ["Ticker", "EPIC"]),
    ("dax.csv", "https://en.wikipedia.org/wiki/DAX", ".DE", "EUR", 1, ["Ticker"]),
    ("mdax.csv", "https://en.wikipedia.org/wiki/MDAX", ".DE", "EUR", 1, ["Symbol", "Ticker"]),
    ("cac40.csv", "https://en.wikipedia.org/wiki/CAC_40", ".PA", "EUR", 1, ["Ticker"]),
    ("ibex35.csv", "https://en.wikipedia.org/wiki/IBEX_35", ".MC", "EUR", 1, ["Ticker"]),
    ("ftsemib.csv", "https://en.wikipedia.org/wiki/FTSE_MIB", ".MI", "EUR", 1, ["Ticker"]),
    ("aex.csv", "https://en.wikipedia.org/wiki/AEX_index", ".AS", "EUR", 1, ["Ticker symbol", "Ticker"]),
    ("smi.csv", "https://en.wikipedia.org/wiki/Swiss_Market_Index", ".SW", "CHF", 1, ["Ticker", "Symbol"]),
    ("omxs30.csv", "https://en.wikipedia.org/wiki/OMX_Stockholm_30", ".ST", "SEK", 1, ["Ticker", "Symbol"]),
]


# Buscador de acciones de Yahoo Finance: las mas grandes (por valor de mercado) de cada pais.
# Es la fuente principal; Wikipedia y la lista WLS completan lo que falte.
YAHOO_PAISES = {"us": 1500, "gb": 250, "de": 200, "fr": 150, "ch": 100, "nl": 60, "es": 80, "it": 100,
                "se": 120, "dk": 50, "no": 60, "fi": 50, "be": 40, "pt": 20, "pl": 40, "ie": 20,
                "jp": 600, "kr": 300, "tw": 300, "hk": 250, "in": 400, "cl": 150}
BOLSAS_EEUU = {"NMS", "NYQ", "NGM", "NCM", "ASE", "BTS", "PCX", "NYS", "NAS"}   # sin OTC
# sufijo de la bolsa local de cada pais (Yahoo tambien lista, por ejemplo, Apple en Frankfurt: se descarta)
SUF_PAIS = {"cl": {".SN"}, "gb": {".L"}, "de": {".DE"}, "fr": {".PA"}, "ch": {".SW"}, "nl": {".AS"}, "es": {".MC"}, "it": {".MI"},
            "se": {".ST"}, "dk": {".CO"}, "no": {".OL"}, "fi": {".HE"}, "be": {".BR"}, "pt": {".LS"}, "pl": {".WA"},
            "ie": {".IR"}, "jp": {".T"}, "kr": {".KS", ".KQ"}, "tw": {".TW"}, "hk": {".HK"}, "in": {".NS"}}
MONEDA_CENTAVOS = {"GBp": ("GBP", 100), "GBX": ("GBP", 100), "ZAc": ("ZAR", 100), "ILA": ("ILS", 100)}


def bajar_yahoo():
    import time
    import pandas as pd
    import yfinance as yf
    from yfinance import EquityQuery
    carpeta = AQUI / "indices"
    carpeta.mkdir(exist_ok=True)
    for pais, n in YAHOO_PAISES.items():
        filas = []
        try:
            q = EquityQuery("eq", ["region", pais])
            for off in range(0, n, 250):
                r = yf.screen(q, offset=off, size=min(250, n - off), sortField="intradaymarketcap", sortAsc=False)
                quotes = (r or {}).get("quotes") or []
                for x in quotes:
                    sym, cur = x.get("symbol"), x.get("currency") or ""
                    if not sym or (pais == "us" and (x.get("exchange") not in BOLSAS_EEUU or "." in sym)):
                        continue
                    suf = "." + sym.rsplit(".", 1)[1] if "." in sym else ""
                    if pais != "us" and suf not in SUF_PAIS.get(pais, {suf}):
                        continue
                    fin = (x.get("financialCurrency") or "").upper()
                    local = MONEDA_CENTAVOS.get(cur, (cur.upper(),))[0]
                    if pais == "cl" and cur.upper() != "CLP":
                        continue      # en Santiago: solo las que transan en pesos (muchas reportan en dolares)
                    if pais not in ("us", "gb", "nl", "ch", "hk", "cl") and fin and fin != local:
                        continue      # empresa extranjera listada en otra bolsa (ej. Apple en Alemania)
                    if pais == "gb" and (sym.startswith("0") or cur.upper() not in ("GBP", "GBP", "GBX", "USD")):
                        continue      # 0HN0.L etc.: listados cruzados de empresas extranjeras en Londres
                    if pais == "gb" and cur.upper() == "USD" and fin and fin != "GBP" and (x.get("marketCap") or 0) > 2e11:
                        continue
                    if pais == "ch" and cur.upper() != "CHF":
                        continue
                    if pais == "nl" and cur.upper() != "EUR":
                        continue
                    mon, div = MONEDA_CENTAVOS.get(cur, (cur.upper(), 1))
                    filas.append({"simbolo": sym, "nombre": (x.get("longName") or x.get("shortName") or sym)[:60],
                                  "moneda": mon, "divisor": div, "sector": x.get("sector") or ""})
                if len(quotes) < 250:
                    break
                time.sleep(1)
            if len(filas) > 10:
                pd.DataFrame(filas).drop_duplicates("simbolo").to_csv(carpeta / f"yahoo_{pais}.csv", index=False)
            print(f"  Yahoo {pais}: {len(filas)}")
        except Exception as e:
            print(f"  Yahoo {pais}: {e.__class__.__name__}: {str(e)[:80]} (uso la copia anterior)")
        time.sleep(1)


def leer_yahoo():
    filas = []
    for f in sorted((AQUI / "indices").glob("yahoo_*.csv")):
        for r in csv.DictReader(open(f, encoding="utf-8")):
            t = r["simbolo"].strip().upper()
            suf = "." + t.rsplit(".", 1)[1] if "." in t else ""
            if suf == "" and "." in t:
                continue
            mon = r["moneda"] or "USD"
            filas.append({"ticker": t, "nombre": r["nombre"], "tipo": "accion",
                          "region": "EE.UU." if suf == "" else PAIS.get(suf, ""), "sector": r.get("sector", ""),
                          "moneda": mon, "divisor": int(float(r.get("divisor") or 1)), "donde": donde_por_sufijo(suf)})
    return filas


def bajar_wiki():
    """En GitHub Actions: lee las tablas de Wikipedia y las guarda en universo/indices/ (si falla,
    se usa la copia anterior)."""
    import io
    import pandas as pd
    carpeta = AQUI / "indices"
    carpeta.mkdir(exist_ok=True)
    for arch, url, suf, mon, div, cols in WIKI:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (mis-inversiones)"})
            html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")
            mejor = None
            for t in pd.read_html(io.StringIO(html)):
                t.columns = [" ".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in t.columns]
                col = next((c for c in t.columns for k in cols if c.strip().lower() == k.lower()), None)
                if col and (mejor is None or len(t) > len(mejor[0])):
                    mejor = (t, col)
            if mejor is None:
                print(f"  {arch}: no encontre la tabla")
                continue
            t, col = mejor
            nom = next((c for c in t.columns if c.lower() in ("security", "company", "name", "constituent", "company name")), None)
            sec = next((c for c in t.columns if "sector" in c.lower() or "industry" in c.lower()), None)
            out = pd.DataFrame({"simbolo": t[col].astype(str).str.strip(),
                                "nombre": t[nom].astype(str) if nom else t[col].astype(str),
                                "sector": t[sec].astype(str) if sec else ""})
            out.to_csv(carpeta / arch, index=False)
            print(f"  {arch}: {len(out)}")
        except Exception as e:
            print(f"  {arch}: {e.__class__.__name__}")


def leer_wiki():
    filas = []
    for arch, _, suf, mon, div, _ in WIKI:
        f = AQUI / "indices" / arch
        if not f.exists():
            continue
        for r in csv.DictReader(open(f, encoding="utf-8")):
            import re
            sym = re.sub(r"\[.*?\]", "", r["simbolo"].split(":")[-1]).strip().upper()   # quita notas [35]
            if not sym or sym == "NAN" or " " in sym:
                continue
            if sym.endswith(suf) and suf:                                 # ya venia con sufijo Yahoo
                sym = sym[: -len(suf)]
            if suf == "":
                sym = sym.replace(".", "-")
            elif suf == ".L":
                sym = sym.rstrip(".").replace(".", "-")         # BT.A -> BT-A (como en Yahoo)
            elif suf in (".ST", ".CO", ".OL", ".HE"):
                sym = sym.replace(" ", "-").replace(".", "-")   # ERIC B -> ERIC-B
            else:
                sym = sym.split(".")[0]                              # algunos vienen con sufijo propio
            t = sym + suf
            region = "EE.UU." if suf == "" else PAIS.get(suf, "")
            filas.append({"ticker": t, "nombre": r["nombre"][:60], "tipo": "accion", "region": region,
                          "sector": r.get("sector", "") if suf == "" else "", "moneda": mon, "divisor": div,
                          "donde": donde_por_sufijo(suf)})
    return filas


def leer_extra():
    """universo/extra.txt: una accion por linea, en formato Bloomberg ('9532 JP') o Yahoo ('9532.T'),
    opcionalmente '| nombre'. Para agregar a mano lo que falte."""
    f = AQUI / "extra.txt"
    filas = []
    if not f.exists():
        return filas
    for linea in open(f, encoding="utf-8"):
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        cod, _, nombre = linea.partition("|")
        cod = cod.strip().upper()
        if " " in cod:
            y = a_yahoo(cod)
            if not y:
                continue
            t, suf, mon, div = y
        else:
            t = cod
            suf = "." + t.rsplit(".", 1)[1] if "." in t else ""
            mon, div = next(((m, d) for s_, m, d in BBG2YF.values() if s_ == suf), ("USD", 1))
        filas.append({"ticker": t, "nombre": (nombre.strip() or t)[:60], "tipo": "accion",
                      "region": "EE.UU." if suf == "" else PAIS.get(suf, ""), "sector": "",
                      "moneda": mon, "divisor": div, "donde": donde_por_sufijo(suf)})
    return filas


def leer_wls():
    filas = []
    for linea in open(AQUI / "wls.txt", encoding="utf-8"):
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        cod, _, nombre = linea.partition("|")
        y = a_yahoo(cod)
        if not y:
            continue
        t, suf, mon, div = y
        filas.append({"ticker": t, "nombre": (nombre.strip() or cod).title()[:60], "tipo": "accion",
                      "region": "EE.UU." if suf == "" else PAIS.get(suf, ""), "sector": "",
                      "moneda": mon, "divisor": div, "donde": donde_por_sufijo(suf)})
    return filas

# (ticker Yahoo, nombre, pais, moneda, divisor)  divisor 100: la bolsa de Londres cotiza en peniques
EUROPA = [
    # Alemania
    ("SAP.DE", "SAP", "Alemania", "EUR", 1), ("SIE.DE", "Siemens", "Alemania", "EUR", 1),
    ("ALV.DE", "Allianz", "Alemania", "EUR", 1), ("DTE.DE", "Deutsche Telekom", "Alemania", "EUR", 1),
    ("MBG.DE", "Mercedes-Benz", "Alemania", "EUR", 1), ("BMW.DE", "BMW", "Alemania", "EUR", 1),
    ("BAS.DE", "BASF", "Alemania", "EUR", 1), ("BAYN.DE", "Bayer", "Alemania", "EUR", 1),
    ("ADS.DE", "Adidas", "Alemania", "EUR", 1), ("IFX.DE", "Infineon", "Alemania", "EUR", 1),
    ("MUV2.DE", "Munich Re", "Alemania", "EUR", 1), ("DB1.DE", "Deutsche Boerse", "Alemania", "EUR", 1),
    ("RHM.DE", "Rheinmetall", "Alemania", "EUR", 1), ("DBK.DE", "Deutsche Bank", "Alemania", "EUR", 1),
    ("VOW3.DE", "Volkswagen", "Alemania", "EUR", 1), ("EOAN.DE", "E.ON", "Alemania", "EUR", 1),
    # Francia
    ("MC.PA", "LVMH", "Francia", "EUR", 1), ("OR.PA", "L'Oreal", "Francia", "EUR", 1),
    ("RMS.PA", "Hermes", "Francia", "EUR", 1), ("TTE.PA", "TotalEnergies", "Francia", "EUR", 1),
    ("SAN.PA", "Sanofi", "Francia", "EUR", 1), ("AIR.PA", "Airbus", "Francia", "EUR", 1),
    ("SU.PA", "Schneider Electric", "Francia", "EUR", 1), ("AI.PA", "Air Liquide", "Francia", "EUR", 1),
    ("BNP.PA", "BNP Paribas", "Francia", "EUR", 1), ("CS.PA", "AXA", "Francia", "EUR", 1),
    ("DG.PA", "Vinci", "Francia", "EUR", 1), ("SAF.PA", "Safran", "Francia", "EUR", 1),
    ("EL.PA", "EssilorLuxottica", "Francia", "EUR", 1), ("KER.PA", "Kering", "Francia", "EUR", 1),
    ("GLE.PA", "Societe Generale", "Francia", "EUR", 1), ("DSY.PA", "Dassault Systemes", "Francia", "EUR", 1),
    # Paises Bajos
    ("ASML.AS", "ASML", "Paises Bajos", "EUR", 1), ("PRX.AS", "Prosus", "Paises Bajos", "EUR", 1),
    ("INGA.AS", "ING", "Paises Bajos", "EUR", 1), ("AD.AS", "Ahold Delhaize", "Paises Bajos", "EUR", 1),
    ("HEIA.AS", "Heineken", "Paises Bajos", "EUR", 1), ("ADYEN.AS", "Adyen", "Paises Bajos", "EUR", 1),
    # España e Italia
    ("ITX.MC", "Inditex", "España", "EUR", 1), ("SAN.MC", "Banco Santander", "España", "EUR", 1),
    ("IBE.MC", "Iberdrola", "España", "EUR", 1), ("BBVA.MC", "BBVA", "España", "EUR", 1),
    ("TEF.MC", "Telefonica", "España", "EUR", 1), ("AMS.MC", "Amadeus", "España", "EUR", 1),
    ("ENEL.MI", "Enel", "Italia", "EUR", 1), ("ISP.MI", "Intesa Sanpaolo", "Italia", "EUR", 1),
    ("UCG.MI", "UniCredit", "Italia", "EUR", 1), ("ENI.MI", "Eni", "Italia", "EUR", 1),
    ("RACE.MI", "Ferrari", "Italia", "EUR", 1),
    # Suiza
    ("NESN.SW", "Nestle", "Suiza", "CHF", 1), ("ROG.SW", "Roche", "Suiza", "CHF", 1),
    ("NOVN.SW", "Novartis", "Suiza", "CHF", 1), ("UBSG.SW", "UBS", "Suiza", "CHF", 1),
    ("ZURN.SW", "Zurich Insurance", "Suiza", "CHF", 1), ("ABBN.SW", "ABB", "Suiza", "CHF", 1),
    ("CFR.SW", "Richemont", "Suiza", "CHF", 1), ("LONN.SW", "Lonza", "Suiza", "CHF", 1),
    # Reino Unido (peniques)
    ("SHEL.L", "Shell", "Reino Unido", "GBP", 100), ("AZN.L", "AstraZeneca", "Reino Unido", "GBP", 100),
    ("HSBA.L", "HSBC", "Reino Unido", "GBP", 100), ("ULVR.L", "Unilever", "Reino Unido", "GBP", 100),
    ("BP.L", "BP", "Reino Unido", "GBP", 100), ("GSK.L", "GSK", "Reino Unido", "GBP", 100),
    ("RIO.L", "Rio Tinto", "Reino Unido", "GBP", 100), ("DGE.L", "Diageo", "Reino Unido", "GBP", 100),
    ("REL.L", "RELX", "Reino Unido", "GBP", 100), ("LSEG.L", "London Stock Exchange", "Reino Unido", "GBP", 100),
    ("BARC.L", "Barclays", "Reino Unido", "GBP", 100), ("LLOY.L", "Lloyds", "Reino Unido", "GBP", 100),
    ("RR.L", "Rolls-Royce", "Reino Unido", "GBP", 100), ("BA.L", "BAE Systems", "Reino Unido", "GBP", 100),
    ("GLEN.L", "Glencore", "Reino Unido", "GBP", 100), ("TSCO.L", "Tesco", "Reino Unido", "GBP", 100),
    # Nordicos
    ("NOVO-B.CO", "Novo Nordisk", "Dinamarca", "DKK", 1), ("DSV.CO", "DSV", "Dinamarca", "DKK", 1),
    ("VOLV-B.ST", "Volvo", "Suecia", "SEK", 1), ("ATCO-A.ST", "Atlas Copco", "Suecia", "SEK", 1),
    ("ERIC-B.ST", "Ericsson", "Suecia", "SEK", 1), ("INVE-B.ST", "Investor AB", "Suecia", "SEK", 1),
    ("EQNR.OL", "Equinor", "Noruega", "NOK", 1), ("DNB.OL", "DNB Bank", "Noruega", "NOK", 1),
]

# Empresas asiaticas que cotizan en Nueva York (ADR), en USD y en horario de EE.UU.
# Es la forma de comprar Asia en XTB y Fintual sin CFD.
ASIA_ADR = [
    ("TSM", "TSMC", "Taiwan"), ("UMC", "United Microelectronics", "Taiwan"), ("ASX", "ASE Technology", "Taiwan"),
    ("BABA", "Alibaba", "China"), ("PDD", "PDD (Temu)", "China"), ("JD", "JD.com", "China"),
    ("BIDU", "Baidu", "China"), ("NTES", "NetEase", "China"), ("TCOM", "Trip.com", "China"),
    ("BEKE", "KE Holdings", "China"), ("LI", "Li Auto", "China"), ("NIO", "NIO", "China"),
    ("XPEV", "XPeng", "China"), ("YUMC", "Yum China", "China"), ("TME", "Tencent Music", "China"),
    ("SONY", "Sony", "Japon"), ("TM", "Toyota", "Japon"), ("HMC", "Honda", "Japon"),
    ("MUFG", "Mitsubishi UFJ", "Japon"), ("SMFG", "Sumitomo Mitsui", "Japon"), ("MFG", "Mizuho", "Japon"),
    ("NMR", "Nomura", "Japon"), ("IX", "ORIX", "Japon"),
    ("INFY", "Infosys", "India"), ("WIT", "Wipro", "India"), ("HDB", "HDFC Bank", "India"),
    ("IBN", "ICICI Bank", "India"), ("RDY", "Dr. Reddy's", "India"),
    ("KB", "KB Financial", "Corea del Sur"), ("SHG", "Shinhan Financial", "Corea del Sur"),
    ("PKX", "POSCO", "Corea del Sur"), ("CPNG", "Coupang", "Corea del Sur"),
    ("SE", "Sea Limited", "Singapur"), ("GRAB", "Grab", "Singapur"),
]

# Acciones asiaticas en su bolsa local (Tokio, Hong Kong, Seul, Taipei, Bombay).
# "XTB?": confirmar en la app que sea accion real y no CFD. Mientras, se usa el costo mas alto.
ASIA_LOCAL = [
    ("7203.T", "Toyota", "Japon", "JPY"), ("6758.T", "Sony", "Japon", "JPY"),
    ("8306.T", "Mitsubishi UFJ", "Japon", "JPY"), ("6861.T", "Keyence", "Japon", "JPY"),
    ("9984.T", "SoftBank Group", "Japon", "JPY"), ("6501.T", "Hitachi", "Japon", "JPY"),
    ("8035.T", "Tokyo Electron", "Japon", "JPY"), ("9983.T", "Fast Retailing (Uniqlo)", "Japon", "JPY"),
    ("7974.T", "Nintendo", "Japon", "JPY"), ("6098.T", "Recruit", "Japon", "JPY"),
    ("4063.T", "Shin-Etsu Chemical", "Japon", "JPY"), ("8058.T", "Mitsubishi Corp", "Japon", "JPY"),
    ("8001.T", "Itochu", "Japon", "JPY"), ("6367.T", "Daikin", "Japon", "JPY"),
    ("4568.T", "Daiichi Sankyo", "Japon", "JPY"), ("6857.T", "Advantest", "Japon", "JPY"),
    ("7011.T", "Mitsubishi Heavy", "Japon", "JPY"), ("9432.T", "NTT", "Japon", "JPY"),
    ("7267.T", "Honda", "Japon", "JPY"), ("6902.T", "Denso", "Japon", "JPY"),
    ("0700.HK", "Tencent", "Hong Kong", "HKD"), ("9988.HK", "Alibaba", "Hong Kong", "HKD"),
    ("3690.HK", "Meituan", "Hong Kong", "HKD"), ("1299.HK", "AIA", "Hong Kong", "HKD"),
    ("1810.HK", "Xiaomi", "Hong Kong", "HKD"), ("1211.HK", "BYD", "Hong Kong", "HKD"),
    ("0388.HK", "Hong Kong Exchanges", "Hong Kong", "HKD"), ("2318.HK", "Ping An", "Hong Kong", "HKD"),
    ("0939.HK", "China Construction Bank", "Hong Kong", "HKD"), ("9618.HK", "JD.com", "Hong Kong", "HKD"),
    ("005930.KS", "Samsung Electronics", "Corea del Sur", "KRW"), ("000660.KS", "SK Hynix", "Corea del Sur", "KRW"),
    ("035420.KS", "Naver", "Corea del Sur", "KRW"), ("005380.KS", "Hyundai Motor", "Corea del Sur", "KRW"),
    ("051910.KS", "LG Chem", "Corea del Sur", "KRW"), ("035720.KS", "Kakao", "Corea del Sur", "KRW"),
    ("2330.TW", "TSMC", "Taiwan", "TWD"), ("2317.TW", "Hon Hai (Foxconn)", "Taiwan", "TWD"),
    ("2454.TW", "MediaTek", "Taiwan", "TWD"), ("2308.TW", "Delta Electronics", "Taiwan", "TWD"),
    ("RELIANCE.NS", "Reliance Industries", "India", "INR"), ("TCS.NS", "Tata Consultancy", "India", "INR"),
    ("HDFCBANK.NS", "HDFC Bank", "India", "INR"), ("INFY.NS", "Infosys", "India", "INR"),
    ("ICICIBANK.NS", "ICICI Bank", "India", "INR"), ("BHARTIARTL.NS", "Bharti Airtel", "India", "INR"),
]

# ETFs que cotizan en EE.UU. (en USD). Sirven de referencia y para el mapa de mercados.
ETFS = [
    ("SPY", "S&P 500", "EE.UU."), ("QQQ", "Nasdaq 100", "EE.UU."), ("IWM", "Empresas chicas EE.UU.", "EE.UU."),
    ("VT", "Mundo entero", "Mundo"), ("VGK", "Europa", "Europa"), ("EWG", "Alemania", "Europa"),
    ("EWU", "Reino Unido", "Europa"), ("EWQ", "Francia", "Europa"), ("EWJ", "Japon", "Asia"),
    ("EWY", "Corea del Sur", "Asia"), ("EWT", "Taiwan", "Asia"), ("FXI", "China grandes empresas", "Asia"),
    ("MCHI", "China amplio", "Asia"), ("INDA", "India", "Asia"), ("VWO", "Emergentes", "Emergentes"),
    ("EWZ", "Brasil", "Latinoamerica"), ("EWW", "Mexico", "Latinoamerica"), ("ECH", "Chile", "Latinoamerica"),
    ("GLD", "Oro", "Materias primas"), ("TLT", "Bonos EE.UU. 20+ años", "Bonos"),
    ("XLK", "Tecnologia EE.UU.", "Sector"), ("XLF", "Financiero EE.UU.", "Sector"),
    ("XLE", "Energia EE.UU.", "Sector"), ("XLV", "Salud EE.UU.", "Sector"), ("SMH", "Semiconductores", "Sector"),
]


def main():
    sp = AQUI / "sp500_wikipedia.csv"
    if "--web" in sys.argv:
        try:
            with urllib.request.urlopen(URL_SP, timeout=30) as r:
                sp.write_bytes(r.read())
        except Exception as e:
            print(f"  S&P 500: {e.__class__.__name__}, uso la copia anterior")
        bajar_yahoo()
        bajar_wiki()
    filas = []
    with open(sp, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            filas.append({"ticker": r["Symbol"].replace(".", "-"), "nombre": r["Security"], "tipo": "accion",
                          "region": "EE.UU.", "sector": r["GICS Sector"], "moneda": "USD", "divisor": 1,
                          "donde": "XTB|Fintual"})
    for t, n, pais, mon, div in EUROPA:
        filas.append({"ticker": t, "nombre": n, "tipo": "accion", "region": pais, "sector": "",
                      "moneda": mon, "divisor": div, "donde": "XTB"})
    for t, n, pais, mon in ASIA_LOCAL:
        filas.append({"ticker": t, "nombre": n, "tipo": "accion", "region": pais, "sector": "Asia (bolsa local)",
                      "moneda": mon, "divisor": 1, "donde": "XTB?"})
    for t, n, pais in ASIA_ADR:
        filas.append({"ticker": t, "nombre": n, "tipo": "accion", "region": pais, "sector": "Asia (ADR)",
                      "moneda": "USD", "divisor": 1, "donde": "XTB|Fintual"})
    for t, n, reg in ETFS:
        filas.append({"ticker": t, "nombre": n, "tipo": "etf", "region": reg, "sector": "",
                      "moneda": "USD", "divisor": 1, "donde": "XTB|Fintual"})
    filas += leer_extra()    # agregadas a mano en universo/extra.txt (primero: no se pisan)
    filas += leer_yahoo()    # buscador de Yahoo: las mas grandes de cada pais
    filas += leer_wiki()     # S&P 400/600 e indices europeos (respaldo; las curadas van primero y no se pisan)
    filas += leer_wls()      # lista del torneo: Asia y emergentes
    vistos, unicas = set(), []
    for r in filas:
        if r["ticker"] not in vistos:
            vistos.add(r["ticker"])
            unicas.append({**r, "activo": 1})
    # Acciones que salieron del indice pero tienen senales registradas: se siguen descargando
    # (activo=0, ya no generan senales) para poder medir como terminaron. Si no, el marcador
    # olvidaria justo las que cayeron.
    previo, reg = AQUI / "instrumentos.csv", AQUI.parent / "registro" / "senales.csv"
    if previo.exists() and reg.exists():
        con_senal = {r["ticker"] for r in csv.DictReader(open(reg, encoding="utf-8"))}
        for r in csv.DictReader(open(previo, encoding="utf-8")):
            if r["ticker"] not in vistos and r["ticker"] in con_senal:
                vistos.add(r["ticker"])
                unicas.append({**r, "activo": 0})
    with open(AQUI / "instrumentos.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(unicas[0]))
        w.writeheader()
        w.writerows(unicas)
    print(f"{len(unicas)} instrumentos")


if __name__ == "__main__":
    main()
