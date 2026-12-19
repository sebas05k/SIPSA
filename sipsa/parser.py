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

import math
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
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return None if math.isnan(float(v)) else float(v)
    s = str(v).strip()
    if s.lower() in _SIN_DATO:
        return None
    try:
        val = float(s.replace(",", "."))
        return None if math.isnan(val) else val
    except ValueError:
        invalidas.append(s)
        return None


def _igual_num(a: float | None, b: float | None) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return a == b


def _resolver_colisiones(registros: list[dict], advertencias: list[str]) -> list[dict]:
    """
    Detecta registros que caen en la misma llave (mercado, producto) dentro de la hoja.
    - Si precio y var_pct coinciden: deduplica y avisa.
    - Si difieren: conserva todos distinguiéndolos y avisa con fila y repr() original,
      evitando que se pierdan variedades reales o que falle la llave primaria de SQLite.
    """
    grupos: dict[tuple[str, str], list[dict]] = {}
    orden_claves: list[tuple[str, str]] = []
    for reg in registros:
        k = (reg["mercado"], reg["producto"])
        if k not in grupos:
            grupos[k] = []
            orden_claves.append(k)
        grupos[k].append(reg)

    salida: list[dict] = []
    usados: set[tuple[str, str]] = set()
    for k in orden_claves:
        items = grupos[k]
        if len(items) == 1:
            salida.append(items[0])
            usados.add(k)
            continue

        unicos: list[dict] = []
        for it in items:
            dup = any(
                _igual_num(it["precio"], u["precio"]) and _igual_num(it["var_pct"], u["var_pct"])
                for u in unicos
            )
            if not dup:
                unicos.append(it)

        mercado, producto = k
        filas_txt = ", ".join(f"fila {it['_fila']}:{it['_raw']!r}" for it in items)
        if len(unicos) == 1:
            advertencias.append(
                f"Registro duplicado exacto en {mercado} / «{producto}» ({filas_txt}); se conservó uno."
            )
            salida.append(unicos[0])
            usados.add(k)
            continue

        advertencias.append(
            f"Colisión de nombre en {mercado} / «{producto}» ({filas_txt}); se conservaron todas las filas."
        )
        flags = {it["variedad_predominante"] for it in unicos}
        contador_var = 2
        for idx, it in enumerate(unicos):
            nuevo_nombre = producto
            if len(flags) == 2 and len(unicos) == 2:
                if it["variedad_predominante"] == 1:
                    nuevo_nombre = f"{producto} (predominante)"
            elif idx > 0:
                nuevo_nombre = f"{producto} (var. {contador_var})"
                contador_var += 1
            while (mercado, nuevo_nombre) in usados:
                nuevo_nombre = f"{producto} (var. {contador_var})"
                contador_var += 1
            copia = dict(it)
            copia["producto"] = nuevo_nombre
            salida.append(copia)
            usados.add((mercado, nuevo_nombre))
    return salida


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
    except Exception as e:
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
    columnas: list[tuple[int, str, str]] = []
    vistos_mercado: set[str] = set()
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
        if mercado in vistos_mercado:
            advertencias.append(f"Encabezado de plaza repetido: {v!r} → «{mercado}» (col {c}).")
        vistos_mercado.add(mercado)
        columnas.append((c, mercado, ciudad))
    if not columnas:
        raise ErrorDeFormato("No encontré ninguna plaza en el encabezado.")
    ultima_col = columnas[-1][0] + 1

    # 4) Filas: clasificar en producto / texto suelto (grupo o nota al pie)
    filas = []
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
                    "_fila": r, "_raw": nombre,
                }
            )

    if invalidas:
        ejemplos = ", ".join(sorted(set(invalidas))[:5])
        advertencias.append(f"{len(invalidas)} celdas con valor no numérico (ej.: {ejemplos}).")

    registros = _resolver_colisiones(registros, advertencias)

    f = fecha or fecha_hoja
    if f is None:
        raise ErrorDeFormato("No hay fecha: ni se indicó ni aparece en la hoja.")

    df = pd.DataFrame(
        [{col: r[col] for col in COLUMNAS} for r in registros],
        columns=COLUMNAS,
    )
    df["fecha"] = f.isoformat()
    mercados_unicos = list(dict.fromkeys(m for _, m, _ in columnas))
    return Anexo(fecha_hoja, df, mercados_unicos, advertencias)
