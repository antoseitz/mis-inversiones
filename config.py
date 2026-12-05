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

# Impuestos a la compra de acciones en algunos paises de Europa (se suman al costo de entrada).
# Reino Unido: stamp duty 0,5%. Francia: 0,4% (empresas grandes). Italia: 0,1%. España: 0,2%.
IMPUESTO_COMPRA = {"Reino Unido": 0.005, "Francia": 0.004, "Italia": 0.001, "España": 0.002}

# Plazo FIJO con que se juzga cada tipo de senal. Se decide de antemano y no se cambia segun los
# resultados: elegir "el plazo que mejor salio" despues de verlos infla la evidencia.
PLAZO = {"ola_hoy": 5, "ola_semana": 10, "pre_ola": 20, "tendencia": 60}
MIN_PERIODOS = 20                  # periodos independientes minimos para tomarse en serio un resultado
BENCHMARK = "SPY"                   # S&P 500: "lo que habria ganado sin hacer nada"
MONEDA_BASE = "CLP"

# ---------------- Descarga ----------------
PERIODO_DESCARGA = "3y"            # 1 año se usa para calentar indicadores, el resto para el historial
DIAS_RETRO_MAX = 520               # en la primera corrida se reconstruyen senales de hasta ~2 años atras

# ---------------- Senales ----------------
LIQ_MIN_USD_MM = 2.0               # volumen transado minimo (millones de USD al dia, promedio 20 dias)
MAX_POR_DIA = {"ola_hoy": 10, "ola_semana": 10, "pre_ola": 10, "tendencia": 10}
ENFRIAMIENTO = {"ola_hoy": 5, "ola_semana": 5, "pre_ola": 10, "tendencia": 21}  # dias antes de repetir la misma accion

NOMBRES_SENAL = {
    "ola_hoy": "Ola de hoy",
    "ola_semana": "Ola de la semana",
    "pre_ola": "Pre-ola",
    "tendencia": "Tendencia larga",
}
DESCRIPCION_SENAL = {
    "ola_hoy": "Subio 3% o mas hoy con al menos 1,5 veces su volumen normal.",
    "ola_semana": "Subio 8% o mas en 5 dias con volumen alto sostenido.",
    "pre_ola": "Todavia no se movio fuerte, pero junta señales previas: cerca de su maximo del año, "
               "volumen creciendo, tendencia positiva y volatilidad comprimida.",
    "tendencia": "Entre las que mas subieron en los ultimos 12 meses (sin contar el ultimo) y sobre su "
                 "promedio de 200 dias. Pensada para mantener semanas o meses.",
}
