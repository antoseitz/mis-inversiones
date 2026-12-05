"""Arma universo/instrumentos.csv: S&P 500 + grandes empresas europeas + ETFs de paises/sectores.

Uso:  python universo/armar_universo.py          (usa sp500_wikipedia.csv local)
      python universo/armar_universo.py --web    (baja la lista actual del S&P 500 antes)
"""
import csv
import sys
import urllib.request
from pathlib import Path

AQUI = Path(__file__).parent
URL_SP = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"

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
        with urllib.request.urlopen(URL_SP, timeout=30) as r:
            sp.write_bytes(r.read())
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
