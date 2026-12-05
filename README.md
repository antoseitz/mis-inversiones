# Mis inversiones

Página: https://antoseitz.github.io/mis-inversiones/

Herramienta personal para ordenar ideas de inversión en acciones de EE.UU., Europa y Asia (las que se
pueden comprar en XTB y Fintual), medida **en pesos chilenos** y **descontando el costo de la app**.

Cada día hábil, después del cierre de Nueva York, un proceso automático (GitHub Actions):

1. baja precios de ~600 instrumentos (S&P 500, grandes europeas, ETFs de países y sectores);
2. calcula las señales del día (olas, pre-olas, tendencia larga);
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

## Pendiente

- Módulo del dólar (GARCH, DEPUC, cobre) con su propio marcador contra la caminata aleatoria.
- Mapa de mercados con modelos (volatilidad GARCH, correlaciones, contagio EE.UU. → Asia).
- Verificar en cada app qué ETFs están disponibles (la columna `donde` es una aproximación).

No es recomendación de inversión.
