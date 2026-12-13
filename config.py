"""Parametros del sistema. Todo lo que uno querria ajustar a mano esta aqui."""

# ---------------- Costos (cuenta en pesos chilenos) ----------------
# XTB con cuenta en CLP: comision 0% (hasta 100.000 EUR al mes) pero cobra 0,5% por convertir
# la moneda al comprar y otro 0,5% al vender. Fintual Acciones: ~0,45% de spread cambiario por lado.
# Se usa el costo de la app mas barata disponible para cada instrumento.
COSTO_POR_LADO = {
    "XTB": 0.005,
    "Fintual": 0.0045,
}

# ---------------- Que se mide ----------------
HORIZONTES = [5, 10, 20, 60]        # dias habiles que se mantiene la compra

# Impuestos a la transaccion segun la bolsa (sufijo Yahoo). Se cargan completos al comprar,
# como aproximacion del total ida y vuelta. Los ADR de Nueva York no pagan ninguno de estos.
# Londres: stamp duty 0,5%. Paris 0,4%. Milan 0,1%. Madrid 0,2%. Hong Kong 0,1% por lado.
# Taiwan 0,3% al vender. India ~0,1% por lado. Corea ~0,15% al vender.
IMPUESTO_POR_BOLSA = {".L": 0.005, ".PA": 0.004, ".MI": 0.001, ".MC": 0.002,
                      ".HK": 0.002, ".TW": 0.003, ".NS": 0.002, ".KS": 0.0015}

# Hora (UTC) en que abre cada bolsa: una senal es "en vivo" si quedo anotada antes de esa hora
# del dia habil siguiente, es decir, si se podia comprar a tiempo.
APERTURA_UTC = {".T": 0.0, ".KS": 0.0, ".TW": 1.0, ".HK": 1.5, ".NS": 3.75}
APERTURA_UTC_EUROPA = 8.0
APERTURA_UTC_EEUU = 14.5

# Plazo FIJO con que se juzga cada tipo de senal. Se decide de antemano y no se cambia segun los
# resultados: elegir "el plazo que mejor salio" despues de verlos infla la evidencia.
PLAZO = {"chile": 60, "ola_resultados": 20, "ola_aprendida": 5, "preola_aprendida": 20, "grandes": 60, "corto": 20, "mercado": 60, "lista": 60, "recomendada": 60, "ola_hoy": 5, "ola_semana": 10, "pre_ola": 20, "tendencia": 60}
MIN_PERIODOS = 20                  # periodos independientes minimos para tomarse en serio un resultado
BENCHMARK = "SPY"                   # S&P 500: "lo que habria ganado sin hacer nada"
MONEDA_BASE = "CLP"

# ---------------- Descarga ----------------
PERIODO_DESCARGA = "3y"            # 1 año se usa para calentar indicadores, el resto para el historial
DIAS_RETRO_MAX = 520               # en la primera corrida se reconstruyen senales de hasta ~2 años atras

# ---------------- Senales ----------------
LIQ_MIN_USD_MM = 2.0               # volumen transado minimo (millones de USD al dia, promedio 20 dias)
LIQ_MIN_RECOMENDACION = 10.0       # para la recomendacion: solo acciones muy transadas (precio estable, poco spread)
LIQ_MIN_GRANDES = 100.0            # lista "grandes y liquidas": empresas que se transan US$100 millones o mas al dia
MAX_POR_DIA = {"chile": 8, "ola_resultados": 5, "ola_aprendida": 5, "preola_aprendida": 5, "grandes": 10, "corto": 5, "mercado": 3, "lista": 10, "recomendada": 10, "ola_hoy": 10, "ola_semana": 10, "pre_ola": 10, "tendencia": 10}
ENFRIAMIENTO = {"chile": 1, "ola_resultados": 40, "ola_aprendida": 5, "preola_aprendida": 10, "grandes": 1, "corto": 20, "mercado": 1, "lista": 1, "recomendada": 21, "ola_hoy": 5, "ola_semana": 5, "pre_ola": 10, "tendencia": 21}  # dias antes de repetir

# ---------------- Recomendacion del mes ----------------
# Se calcula cada dia. Se registran solo las que ENTRAN a la lista (una accion no se vuelve a
# registrar antes de ~1 mes), y cada una se mide a ~3 meses.
# Pesos del puntaje FIJADOS DE ANTEMANO segun los estudios, no ajustados a los resultados:
PESOS_RECOMENDACION = {"momentum_12_1": 0.50, "cerca_maximo_52s": 0.25, "volumen_semanal": 0.25}
MAX_POR_GRUPO = 2                  # maximo de acciones del mismo sector / pais en la cartera
PESO_MAXIMO = 0.20                 # ninguna accion mas del 20% de la cartera
CASTIGO_JAPON = 0.85
# Precio "congelado": volatilidad de 20 dias bajo 8% anual. Casi siempre es una empresa con una oferta de
# compra en efectivo aceptada (el precio queda pegado al precio de la oferta): ya no tiene de donde subir.
VOL_MIN_CONGELADA = 8.0
# Para lo que ya tienes: "considerar vender" solo si cae bajo su promedio de 200 dias o su
# momentum queda en el 35% mas bajo. Entre 35% y 50% se mantiene (no vale pagar 1% por poco).
UMBRAL_VENTA_MOMENTUM = 0.35               # el momentum ha sido debil en Japon (Asness, Moskowitz y Pedersen)

# ---------------- Corto plazo (1 mes) ----------------
# Regla fijada de antemano a partir de la evidencia (ver README): ola de la semana (subio >= 8% en 5
# dias con volumen) EN una accion que ya venia fuerte (sobre su promedio de 200 dias, momentum en la
# mitad superior), liquida, y sin estar recalentada (RSI < 80). Se mide a 20 dias habiles.
CORTO_LIQ_MIN = 10.0
CORTO_RSI_MAX = 80

# ---------------- Chile (Bolsa de Santiago) ----------------
# Se compran en pesos con una corredora chilena: sin cambio de moneda. Comision tipica ~0,3% por lado
# (varia segun corredora). Misma regla de momentum que la recomendacion, rankeada solo entre acciones
# chilenas, con liquidez minima mas baja (la bolsa chilena transa mucho menos).
COSTO_CHILE = 0.003
LIQ_MIN_CHILE = 0.3                # millones de US$ al dia

NOMBRES_SENAL = {
    "chile": "Chile: lista del día",
    "ola_resultados": "Ola de resultados",
    "ola_aprendida": "Ola aprendida",
    "preola_aprendida": "Pre-ola aprendida",
    "grandes": "Grandes y líquidas",
    "corto": "Corto plazo (1 mes)",
    "lista": "Lista completa del día",
    "mercado": "Las 3 mejores de cada mercado",
    "recomendada": "Entradas nuevas a la lista",
    "ola_hoy": "Ola de hoy",
    "ola_semana": "Ola de la semana",
    "pre_ola": "Pre-ola",
    "tendencia": "Tendencia larga",
}
DESCRIPCION_SENAL = {
    "chile": "Acciones de la Bolsa de Santiago con la misma regla de la recomendación (momentum 12 meses, cerca "
             "del máximo, volumen semanal, sobre su promedio de 200 días, sin recalentadas), comparadas solo "
             "entre chilenas. Se mide comprando la lista de cualquier día y manteniéndola ~3 meses.",
    "ola_resultados": "El día que publicó sus resultados trimestrales subió 4% o más con al menos el doble de su "
                      "volumen normal (señal de sorpresa positiva). Los estudios (deriva post-resultados, Bernard y "
                      "Thomas 1989) muestran que estas acciones tienden a seguir subiendo semanas. Se mantiene ~20 "
                      "días hábiles. Máximo 5 por día.",
    "ola_aprendida": "Olas de hoy que se parecen a las que funcionaron: se puntúan con los patrones que la página "
                     "encontró y comprobó en las olas cerradas (ver Historial de olas). Se registran solo si su "
                     "probabilidad estimada supera en 4 puntos al promedio. Se miden en vivo desde el 14-dic-2026 "
                     "contra la ola de hoy normal: así se sabe si aprender sirve.",
    "preola_aprendida": "Lo mismo para las pre-olas: las que se parecen a las pre-olas que funcionaron. Se mantienen "
                        "~20 días hábiles. Medidas en vivo desde el 14-dic-2026.",
    "grandes": "La misma regla de la recomendación (momentum 12 meses, cerca del máximo, volumen semanal, sobre su "
               "promedio de 200 días, sin recalentadas), pero solo entre empresas que se transan US$100 millones o "
               "más al día. Las 10 del día; se mide comprando la lista de cualquier día y manteniéndola ~3 meses.",
    "corto": "Acción que ya venía fuerte (sobre su promedio de 200 días y con momentum) y que esta semana "
             "arrancó: subió 8% o más en 5 días con volumen alto. Se compra cerca del cierre y se mantiene "
             "~20 días hábiles (1 mes). Máximo 5 por día.",
    "mercado": "Misma regla, pero las 3 mejores dentro de cada mercado (EE.UU., Europa, Japón, Corea, "
               "Taiwán, Hong Kong, India, Asia en Nueva York). Para quien quiere invertir en un mercado puntual.",
    "lista": "Las 10 acciones de la recomendación de cada día, todas (no solo las nuevas). "
             "Mide lo que pasa si compras la lista de cualquier día y la mantienes ~3 meses.",
    "recomendada": "Acciones que más subieron en 12 meses sin contar el último (momentum), cerca de su "
                   "máximo del año y con volumen semanal inusualmente alto. Sobre su promedio de 200 días. "
                   "Se descartan las que subieron demasiado en la última semana (tienden a devolver). "
                   "Pensada para mantener ~3 meses y revisar una vez al mes.",
    "ola_hoy": "Subio 3% o mas hoy con al menos 1,5 veces su volumen normal.",
    "ola_semana": "Subio 8% o mas en 5 dias con volumen alto sostenido.",
    "pre_ola": "Todavia no se movio fuerte, pero junta señales previas: cerca de su maximo del año, "
               "volumen creciendo, tendencia positiva y volatilidad comprimida.",
    "tendencia": "Entre las que mas subieron en los ultimos 12 meses (sin contar el ultimo) y sobre su "
                 "promedio de 200 dias. Pensada para mantener semanas o meses.",
}
