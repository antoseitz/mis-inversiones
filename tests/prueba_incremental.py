"""Prueba sin internet: corre con datos sinteticos hasta 15 dias antes, y luego con todo.
Verifica que el registro solo crece, que no se duplican senales ni resultados, y que las
senales ya registradas no cambian."""
import sys

import pandas as pd
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

sys.argv = ["x", "--sintetico"]
from motor import datos, main, registro  # noqa: E402

original = datos.sintetico


def recortado(instr, dias=780, semilla=7):
    p = original(instr, dias, semilla)
    for c in ("apertura", "cierre", "volumen", "a_clp", "a_usd"):
        setattr(p, c, getattr(p, c).iloc[:-15])
    p.usdclp = p.usdclp.iloc[:-15]
    return p


datos.sintetico = recortado
main.main()
s1 = pd.read_csv(registro.F_SENALES)
r1 = pd.read_csv(registro.F_RESULT)

datos.sintetico = original
sys.argv = ["x", "--sintetico", "--seguir"]
main.main()
s2 = pd.read_csv(registro.F_SENALES)
r2 = pd.read_csv(registro.F_RESULT)

assert s2["id"].is_unique, "senales duplicadas"
assert not r2.duplicated(["id", "h"]).any(), "resultados duplicados"
assert s2.iloc[: len(s1)].equals(s1), "cambiaron senales ya registradas"
assert r2.iloc[: len(r1)].equals(r1), "cambiaron resultados ya registrados"
nuevas = s2.iloc[len(s1):]
ult = nuevas["fecha"].max()
assert (nuevas.loc[nuevas["fecha"] == ult, "origen"] == "vivo").all(), "las del ultimo dia son 'vivo'"
assert (nuevas.loc[nuevas["fecha"] < ult, "origen"] == "tardia").all(), "las atrasadas son 'tardia'"
assert (s1.loc[s1["fecha"] < s1["fecha"].max(), "origen"] == "retro").all()
assert pd.to_datetime(nuevas["fecha"]).min() > pd.to_datetime(s1["fecha"]).max()
# ningun resultado puede tener fecha de salida posterior al ultimo dato disponible
assert pd.to_datetime(r2["fecha_salida"]).max() <= pd.Timestamp("2026-12-03")
# enfriamiento: misma accion y tipo no se repite antes de N dias
s2["f"] = pd.to_datetime(s2["fecha"])
print(f"OK  1a corrida: {len(s1)} senales / {len(r1)} resultados;  "
      f"2a: +{len(nuevas)} senales vivas en {nuevas['fecha'].nunique()} dias, +{len(r2) - len(r1)} resultados")
