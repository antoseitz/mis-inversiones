"""Cliente minimo de la API de la Base de Datos Estadisticos (BDE) del Banco Central de Chile.

Credenciales (secretos de GitHub, nunca en el codigo):
  BCCH_TOKEN                   recomendado (BDE > Mi cuenta > Apikey Token)
  BCCH_USUARIO + BCCH_CLAVE    alternativa (correo y clave de la BDE)
Documentacion: https://si3.bcentral.cl/estadisticas/Principal1/Web_Services/documentacion_en.html
"""
import json
import os
import time
import unicodedata
import urllib.parse
import urllib.request

import pandas as pd

BASE = "https://si3.bcentral.cl/SieteRestWS/SieteRestWS.ashx"


def hay_credenciales() -> bool:
    return bool(os.environ.get("BCCH_TOKEN") or (os.environ.get("BCCH_USUARIO") and os.environ.get("BCCH_CLAVE")))


def tapar(texto: str) -> str:
    """Borra de un mensaje cualquier forma de las credenciales (tal cual o codificadas en URL)."""
    for k in ("BCCH_TOKEN", "BCCH_CLAVE", "BCCH_USUARIO"):
        v = os.environ.get(k)
        if v:
            for forma in {v, urllib.parse.quote(v), urllib.parse.quote_plus(v), urllib.parse.quote(v, safe="")}:
                texto = texto.replace(forma, "***")
    texto = __import__("re").sub(r"(token|pass|user)=[^&\s]+", r"\1=***", texto)
    return texto


def _get(params: dict) -> dict:
    """Prueba con el token y, si falla, con usuario y clave."""
    errores = []
    for modo in ("token", "clave"):
        p = dict(params)
        if modo == "token" and os.environ.get("BCCH_TOKEN"):
            p["token"] = os.environ["BCCH_TOKEN"]
        elif modo == "clave" and os.environ.get("BCCH_USUARIO") and os.environ.get("BCCH_CLAVE"):
            p["user"], p["pass"] = os.environ["BCCH_USUARIO"], os.environ["BCCH_CLAVE"]
        else:
            continue
        try:
            return _pedir(BASE + "?" + urllib.parse.urlencode(p))
        except RuntimeError as e:
            errores.append(f"[{modo}] {e}")
    raise RuntimeError(" ; ".join(errores) or "sin credenciales")


def _pedir(url: str) -> dict:
    ultimo = None
    for intento in range(3):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                crudo = r.read()
            try:
                texto = crudo.decode("utf-8")
            except UnicodeDecodeError:          # el BCCh a veces responde en latin-1
                texto = crudo.decode("latin-1")
            try:
                d = json.loads(texto)
            except json.JSONDecodeError:
                raise RuntimeError(f"respuesta no es JSON: {tapar(' '.join(texto.split())[:160])}")
            if str(d.get("Codigo")) != "0":
                raise RuntimeError(f"BCCh respondio {d.get('Codigo')}: {d.get('Descripcion')}")
            return d
        except Exception as e:      # el mensaje nunca incluye la URL (llevaria la clave)
            ultimo = e
            time.sleep(5 * (intento + 1))
    msg = tapar(str(ultimo))
    raise RuntimeError(f"No se pudo consultar la API del Banco Central: {ultimo.__class__.__name__}: {msg}")


def serie(codigo: str, desde: str) -> pd.Series:
    d = _get({"function": "GetSeries", "timeseries": codigo, "firstdate": desde,
              "lastdate": pd.Timestamp.today().strftime("%Y-%m-%d")})
    obs = (d.get("Series") or {}).get("Obs") or []
    s = pd.Series({pd.to_datetime(o["indexDateString"], format="%d-%m-%Y"): pd.to_numeric(o["value"], errors="coerce")
                   for o in obs}, dtype=float).sort_index()
    return s.dropna()


def _norm(x: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", x.lower()) if unicodedata.category(c) != "Mn")


def buscar(grupos_de_palabras, frecuencia="DAILY"):
    """Devuelve las series diarias cuyo titulo en español contiene TODAS las palabras de alguno de
    los grupos, ordenadas por la observacion mas reciente."""
    d = _get({"function": "SearchSeries", "frequency": frecuencia})
    out = []
    for s in d.get("SeriesInfos") or []:
        t = _norm(s.get("spanishTitle") or "")
        if any(all(_norm(w) in t for w in grupo) for grupo in grupos_de_palabras):
            ult = pd.to_datetime(s.get("lastObservation"), format="%d-%m-%Y", errors="coerce")
            out.append({"id": s["seriesId"], "titulo": s.get("spanishTitle"), "ultima": ult})
    return sorted(out, key=lambda x: (pd.isna(x["ultima"]), -(x["ultima"].value if pd.notna(x["ultima"]) else 0)))
