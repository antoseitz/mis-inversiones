"""La recomendacion registrada dia a dia (como en produccion) debe ser identica a la reconstruida de
una vez hacia atras: las mismas acciones entran a la lista los mismos dias."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from motor import datos, senales  # noqa: E402

instr = pd.read_csv(Path(__file__).resolve().parent.parent / "universo" / "instrumentos.csv")
p = datos.sintetico(instr)
info = instr.set_index("ticker")
acc = [t for t in p.cierre.columns if info.loc[t, "tipo"] == "accion"]
cand = senales.candidatos(senales.indicadores(p), acc)
cand = {k: cand[k] for k in ("recomendada", "lista")}
grupos = {t: info.loc[t, "region"] for t in acc}
cal = p.cierre.index
fechas = list(cal[300:520])

lote = pd.DataFrame(senales.elegir(cand, fechas, None, cal, grupos))
prev = pd.DataFrame(columns=["fecha", "ticker", "tipo", "puntaje"])
for d in fechas:
    nuevas = pd.DataFrame(senales.elegir(cand, [d], prev, cal, grupos))
    prev = pd.concat([prev, nuevas], ignore_index=True)
k = lambda x: set(zip(pd.to_datetime(x["fecha"]), x["ticker"], x["tipo"]))
assert k(lote) == k(prev), f"distintas: {len(k(lote) ^ k(prev))}"
# cada dia, 'lista' tiene exactamente la lista completa y 'recomendada' es un subconjunto de ella
for d in fechas[-5:]:
    hoy = {t for t, _ in senales.lista_del_dia(cand["recomendada"], d, grupos)}
    assert set(lote[(lote.tipo == "lista") & (lote.fecha == d)].ticker) == hoy
    assert set(lote[(lote.tipo == "recomendada") & (lote.fecha == d)].ticker) <= hoy
print(f"OK  {len(lote)} registros iguales en lote y dia a dia "
      f"({(lote.tipo == 'recomendada').sum()} entradas nuevas, {(lote.tipo == 'lista').sum()} de lista completa)")
