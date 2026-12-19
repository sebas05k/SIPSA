"""
limpieza.py — normalización de nombres.

El DANE escribe los mismos mercados y productos de formas distintas según el día
(saltos de línea, espacios dobles, caracteres invisibles, asteriscos, mayúsculas).
Aquí se reducen a una forma canónica para que una serie no se parta en dos.
"""

from __future__ import annotations

import re
import unicodedata


def _quitar_invisibles(s: str) -> str:
    """
    Elimina caracteres de formato invisibles (categoría Unicode Cf: ZWSP, BOM,
    guion blando, marcas bidireccionales) y convierte controles (Cc) en espacio.
    """
    out = []
    for c in s:
        cat = unicodedata.category(c)
        if cat == "Cf":
            continue
        if cat == "Cc":
            out.append(" ")
        else:
            out.append(c)
    return "".join(out)


def limpiar_texto(s) -> str:
    """Colapsa espacios, invisibles y saltos de línea; deja 'Ciudad, Plaza' con una sola coma."""
    s = unicodedata.normalize("NFC", str(s or ""))
    s = _quitar_invisibles(s)
    s = re.sub(r"\s+", " ", s).strip()
    return re.sub(r"\s*,\s*", ", ", s)


def clave(s) -> str:
    """Sin tildes, minúsculas, solo letras y números. Sirve para comparar nombres."""
    s = unicodedata.normalize("NFD", str(s or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", s.lower())


# Variantes de nombre de plaza que el DANE ha usado (clave -> nombre canónico).
# Si aparece un mercado nuevo no listado aquí, el pipeline lo avisa en el log.
ALIAS_MERCADOS = {
    clave("Cali, Santa Helena"): "Cali, Santa Elena",
    clave("Pereira, La 41"): "Pereira, La 41-Impala",
    clave("Ibagué, Plaza La 21"): "Ibagué, La 21",
}


def canon_mercado(nombre) -> tuple[str, str]:
    """('Medellín,\\nCMA') -> ('Medellín, CMA', 'Medellín'). Devuelve (mercado, ciudad)."""
    mercado = limpiar_texto(nombre)
    mercado = ALIAS_MERCADOS.get(clave(mercado), mercado)
    ciudad = mercado.split(",")[0].strip()
    return mercado, ciudad


def canon_producto(nombre) -> tuple[str, bool]:
    """
    ('Aguacate *') -> ('Aguacate', True). El asterisco del DANE significa
    «variedad predominante en el mercado»; se guarda aparte y se quita del nombre.
    """
    s = limpiar_texto(nombre)
    predominante = s.endswith("*") or s.startswith("*")
    s = limpiar_texto(s.strip("* "))
    s = s[:1].upper() + s[1:].lower() if s else s
    return s, predominante


GRUPOS = (
    ("verdura", "Verduras y hortalizas"),
    ("hortaliza", "Verduras y hortalizas"),
    ("fruta", "Frutas frescas"),
    ("tuberc", "Tubérculos, raíces y plátanos"),
    ("raice", "Tubérculos, raíces y plátanos"),
    ("platano", "Tubérculos, raíces y plátanos"),
)


def canon_grupo(nombre) -> tuple[str, bool]:
    """Devuelve (grupo canónico, reconocido). Si no se reconoce, deja el texto limpio."""
    k = clave(nombre)
    for fragmento, canonico in GRUPOS:
        if fragmento in k:
            return canonico, True
    return limpiar_texto(nombre), False
