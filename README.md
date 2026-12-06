# Mis inversiones

Página: https://antoseitz.github.io/mis-inversiones/

Herramienta personal para ordenar ideas de inversión en acciones de EE.UU., Europa y Asia (las que se
pueden comprar en XTB y Fintual), medida **en pesos chilenos** y **descontando el costo de la app**.

Cada día hábil, después del cierre de Nueva York, un proceso automático (GitHub Actions):

1. baja precios de ~600 instrumentos (S&P 500, grandes europeas, ETFs de países y sectores);
2. arma la **recomendación del mes** (el primer día hábil de cada mes): momentum de 12 meses,
   cercanía al máximo del año y volumen semanal alto, según estudios académicos; plazo ~3 meses,
   pesos según volatilidad y diversificada por sector/país. También calcula las señales de corto plazo
   (olas, pre-olas, tendencia larga), que quedan "solo para mirar";
3. las **anota en un registro permanente** (`registro/senales.csv`);
4. revisa las señales antiguas cuyo plazo ya se cumplió y anota si ganaron o perdieron
   (`registro/resultados.csv`), comparando con el S&P 500 en las mismas fechas;
5. publica la página.

## Estructura

| Carpeta | Qué hay |
|---|---|
| `config.py` | Costos por app, plazos, umbrales. Lo único que normalmente se toca. |
| `motor/datos.py` | Descarga de Yahoo y conversión a pesos. |
| `motor/senales.py` | Indicadores y reglas de cada señal. |
| `motor/registro.py` | Registro de señales, cálculo de resultados y marcador. |
| `motor/main.py` | La corrida diaria. |
| `universo/` | Lista de instrumentos y dónde se compra cada uno. |
| `registro/` | Historial. Solo se agregan filas. |
| `docs/` | La página (GitHub Pages). |

## Correr en el computador

```
pip install -r requirements.txt
python -m motor.main --sintetico   # prueba con datos inventados, sin internet
python -m motor.main               # datos reales
```

## Privacidad

El repositorio es público. **No guardar aquí montos, posiciones ni claves.** Si más adelante se usa
la API del Banco Central, la clave va en *Settings → Secrets*, nunca en el código.

## Reglas que se miden (plazo fijo, decidido de antemano)

| Regla | Qué busca | Plazo | Dónde se ve |
|---|---|---|---|
| Recomendación (lista) | momentum 12-1 + cerca del máximo + volumen semanal, liquidez ≥ 10 MM USD | 60 días | ② Qué comprar |
| Por mercado | lo mismo, las 3 mejores de cada mercado | 60 días | ② (selector) |
| Corto plazo | ola de la semana en una acción que ya venía fuerte, RSI < 80 | 20 días | ⑦ |
| Pre-ola (anticipar) | cerca del máximo, volumen despertando, precio quieto, tendencia, resultados, analistas, correlación | 5 y 20 días; además "¿se hizo ola en 5 días?" | ⑦ |
| Olas y tendencia | las del radar antiguo, solo para mirar | 5/10/60 días | ⑦ y ⑥ |

Fuentes externas diarias: Yahoo (precios, buscador, fundamentales, tendencias por región), Banco Central
de Chile (dólar, DEPUC, tasa, cobre), ApeWisdom (Reddit) y StockTwits (solo EE.UU.), calendario oficial
de Fed, BCE, BCCh y BLS (`universo/calendario.csv`, editable).

## Pendiente

- Módulo del dólar (GARCH, DEPUC, cobre) con su propio marcador contra la caminata aleatoria.
- Mapa de mercados con modelos (volatilidad GARCH, correlaciones, contagio EE.UU. → Asia).
- Verificar en cada app qué ETFs están disponibles (la columna `donde` es una aproximación).

No es recomendación de inversión.
