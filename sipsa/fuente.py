"""
fuente.py — dónde y cuándo publica el DANE el anexo diario del SIPSA.

El anexo es un Excel con URL predecible a partir de la fecha:
    https://www.dane.gov.co/files/operaciones/SIPSA/anex-SIPSADiario-27feb2026.xlsx
Solo se publica de lunes a viernes; los festivos tampoco tienen anexo.
"""

from __future__ import annotations

from datetime import date, timedelta

BASE_URL = "https://www.dane.gov.co/files/operaciones/SIPSA/"
MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
USER_AGENT = "Mozilla/5.0 (precios-sipsa; proyecto personal de analisis de precios)"


def nombre_anexo(d: date) -> str:
    return f"anex-SIPSADiario-{d.day:02d}{MESES[d.month - 1]}{d.year}.xlsx"


def url_anexo(d: date) -> str:
    return BASE_URL + nombre_anexo(d)


def es_dia_habil(d: date) -> bool:
    return d.weekday() < 5


def rango_habil(desde: date, hasta: date) -> list[date]:
    """Lunes a viernes entre dos fechas (ambas incluidas), en orden ascendente."""
    dias, d = [], desde
    while d <= hasta:
        if es_dia_habil(d):
            dias.append(d)
        d += timedelta(days=1)
    return dias


def dias_habiles_hasta(fin: date, n: int) -> list[date]:
    """Los últimos n días hábiles que terminan en `fin` (incluido si es hábil)."""
    dias, d = [], fin
    while len(dias) < n:
        if es_dia_habil(d):
            dias.append(d)
        d -= timedelta(days=1)
    return sorted(dias)


def descargar(d: date, timeout: int = 60, reintentos: int = 3) -> tuple[bytes | None, str]:
    """
    Descarga el anexo de un día.
    Devuelve (contenido, motivo). contenido es None si el DANE aún no lo publicó
    (404, festivo o respuesta que no es un Excel); eso NO es un error del pipeline.
    Los errores de red o de servidor (5xx) sí lanzan excepción después de reintentar.
    """
    import time

    import requests

    url = url_anexo(d)
    ultimo_error: Exception | None = None
    for intento in range(1, reintentos + 1):
        try:
            r = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
            if r.status_code == 404:
                return None, "sin publicación (404)"
            r.raise_for_status()
            if not r.content.startswith(b"PK"):  # un .xlsx es un zip
                return None, "la respuesta no es un Excel (¿página de error?)"
            return r.content, "ok"
        except requests.RequestException as e:
            ultimo_error = e
            if intento < reintentos:
                time.sleep(2 * intento)
    raise RuntimeError(f"No se pudo descargar {url}: {ultimo_error}")
