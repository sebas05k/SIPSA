"""
parser.py — lee el anexo diario del SIPSA (Excel) y lo convierte a formato largo.

Estructura del anexo (verificada con el archivo del 18-nov-2026):
  - A2: fecha en texto («Miércoles 18 de noviembre de 2026»).
  - Fila de plazas: «Precio $/Kg» en A y, en celdas combinadas, el nombre de cada
    plaza («Bogotá, Corabastos»). Debajo, por plaza, dos columnas: «Precio» y «Var %».
  - Filas de grupo («Frutas frescas»): solo la columna A tiene texto.
  - Filas de producto: nombre en A y un par (precio, var) por plaza; «n.d.» = sin dato.
  - Notas al pie («*Variedad predominante…», «n.d. : no disponible») también
    solo traen la columna A, así que se distinguen de los grupos mirando si
    debajo hay productos.

El parser localiza todo por contenido (no por números de fila ni de columna fijos),
porque el número de plazas cambia según el día de la semana.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from io import BytesIO
from pathlib import Path

import pandas as pd

from .fuente import MESES  # noqa: F401  (se reexporta por comodidad)
from .limpieza import canon_grupo, canon_mercado, canon_producto, clave

MESES_ES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}
_FECHA_RE = re.compile(r"(\d{1,2})\s+de\s+([a-záéíóú]+)\s+de\s+(\d{4})", re.IGNORECASE)
_SIN_DATO = {"", "nd", "n.d", "n.d.", "-", "--", "na", "n.a."}

COLUMNAS = ["fecha", "mercado", "ciudad", "grupo", "producto",
            "variedad_predominante", "precio", "var_pct"]


class ErrorDeFormato(ValueError):
    """El Excel no tiene la estructura esperada del anexo SIPSA."""


@dataclass
class Anexo:
    fecha_hoja: date | None
    datos: pd.DataFrame
    mercados: list[str]
    advertencias: list[str] = field(default_factory=list)


def fecha_desde_texto(texto) -> date | None:
    m = _FECHA_RE.search(str(texto or ""))
    if not m:
        return None
    mes = MESES_ES.get(m.group(2).lower())
    if not mes:
        return None
    try:
        return date(int(m.group(3)), mes, int(m.group(1)))
    except ValueError:
        return None


def _num(v, invalidas: list) -> float | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s.lower() in _SIN_DATO:
        return None
    try:
        return float(s.replace(",", "."))
    except ValueError:
        invalidas.append(s)
        return None


def leer_anexo(origen, fecha: date | None = None) -> Anexo:
    """
    origen: ruta, bytes o archivo abierto del .xlsx.
    fecha: fecha a asignar a las filas (normalmente la del nombre del archivo).
           Si no se da, se usa la que trae la hoja.
    """
    from openpyxl import load_workbook

    if isinstance(origen, (bytes, bytearray)):
        origen = BytesIO(origen)
    elif isinstance(origen, Path):
        origen = str(origen)
    try:
        wb = load_workbook(origen, data_only=True)
    except Exception as e:  # zip corrupto, no es xlsx, etc.
        raise ErrorDeFormato(f"No se pudo abrir el Excel: {e}") from e
    ws = wb["Boletín diario"] if "Boletín diario" in wb.sheetnames else wb.worksheets[0]

    advertencias: list[str] = []

    # 1) Fecha de la hoja (primeras filas, columna A)
    fecha_hoja = None
    for r in range(1, 9):
        fecha_hoja = fecha_desde_texto(ws.cell(r, 1).value)
        if fecha_hoja:
            break
    if fecha_hoja is None:
        advertencias.append("No encontré la fecha dentro de la hoja.")

    # 2) Fila de encabezado de plazas: la que dice «Precio $/Kg» en la columna A
    fila_h = next(
        (r for r in range(1, 15) if clave(ws.cell(r, 1).value).startswith("precio")), None
    )
    if fila_h is None:
        raise ErrorDeFormato("No encontré el encabezado «Precio $/Kg».")

    # 3) Plazas: cada celda con texto en la fila de encabezado abre un par (Precio, Var %)
    columnas: list[tuple[int, str, str]] = []  # (columna del precio, mercado, ciudad)
    for c in range(2, ws.max_column + 1):
        v = ws.cell(fila_h, c).value
        if not (isinstance(v, str) and v.strip()):
            continue
        sub_p = clave(ws.cell(fila_h + 1, c).value)
        sub_v = clave(ws.cell(fila_h + 1, c + 1).value)
        if sub_p != "precio" or not sub_v.startswith("var"):
            advertencias.append(f"Plaza «{v.strip()}» sin columnas Precio/Var %; se omite.")
            continue
        mercado, ciudad = canon_mercado(v)
        columnas.append((c, mercado, ciudad))
    if not columnas:
        raise ErrorDeFormato("No encontré ninguna plaza en el encabezado.")
    ultima_col = columnas[-1][0] + 1

    # 4) Filas: clasificar en producto / texto suelto (grupo o nota al pie)
    filas = []  # (fila, nombre, tiene_datos)
    for r in range(fila_h + 2, ws.max_row + 1):
        nombre = ws.cell(r, 1).value
        if nombre is None or not str(nombre).strip():
            continue
        tiene = any(ws.cell(r, c).value is not None for c in range(2, ultima_col + 1))
        filas.append((r, str(nombre), tiene))

    registros, invalidas = [], []
    grupo_actual, grupo_ok = None, True
    for i, (r, nombre, tiene) in enumerate(filas):
        if not tiene:
            # Es grupo solo si la siguiente fila con texto es un producto; si no, nota al pie.
            siguiente_es_producto = i + 1 < len(filas) and filas[i + 1][2]
            if siguiente_es_producto:
                grupo_actual, grupo_ok = canon_grupo(nombre)
                if not grupo_ok:
                    advertencias.append(f"Grupo no reconocido: «{nombre.strip()}».")
            continue
        if grupo_actual is None:
            raise ErrorDeFormato(f"Producto «{nombre.strip()}» (fila {r}) antes de cualquier grupo.")
        producto, predominante = canon_producto(nombre)
        for c, mercado, ciudad in columnas:
            precio = _num(ws.cell(r, c).value, invalidas)
            var = _num(ws.cell(r, c + 1).value, invalidas)
            if precio is None and var is None:
                continue
            registros.append(
                {
                    "fecha": None, "mercado": mercado, "ciudad": ciudad,
                    "grupo": grupo_actual, "producto": producto,
                    "variedad_predominante": int(predominante),
                    "precio": precio, "var_pct": var,
                }
            )

    if invalidas:
        ejemplos = ", ".join(sorted(set(invalidas))[:5])
        advertencias.append(f"{len(invalidas)} celdas con valor no numérico (ej.: {ejemplos}).")

    df = pd.DataFrame(registros, columns=COLUMNAS)
    f = fecha or fecha_hoja
    if f is None:
        raise ErrorDeFormato("No hay fecha: ni se indicó ni aparece en la hoja.")
    df["fecha"] = f.isoformat()
    return Anexo(fecha_hoja, df, [m for _, m, _ in columnas], advertencias)
