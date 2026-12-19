"""
db.py — almacenamiento en SQLite.

Una fila por (fecha, mercado, producto). La carga de un día es idempotente:
se borran las filas de esa fecha y se vuelven a insertar dentro de una transacción,
así que correr el pipeline una vez o cien da el mismo resultado.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS precios (
    fecha                 TEXT    NOT NULL,
    mercado               TEXT    NOT NULL,
    ciudad                TEXT    NOT NULL,
    grupo                 TEXT    NOT NULL,
    producto              TEXT    NOT NULL,
    variedad_predominante INTEGER NOT NULL DEFAULT 0,
    precio                REAL,
    var_pct               REAL,
    PRIMARY KEY (fecha, mercado, producto)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS cargas (
    fecha        TEXT PRIMARY KEY,
    archivo      TEXT,
    filas        INTEGER,
    mercados     INTEGER,
    productos    INTEGER,
    cargado_en   TEXT,
    advertencias TEXT
);
"""


def conectar(ruta) -> sqlite3.Connection:
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(ruta)
    con.executescript(SCHEMA)
    return con


def guardar_dia(con: sqlite3.Connection, fecha: str, df: pd.DataFrame,
                archivo: str, advertencias: list[str]) -> int:
    # NaN -> None explícito (así se guarda NULL sin depender de la versión de pandas)
    filas = [[None if (isinstance(x, float) and x != x) else x for x in fila]
             for fila in df.values.tolist()]
    with con:  # transacción: o entra todo el día o no entra nada
        con.execute("DELETE FROM precios WHERE fecha = ?", (fecha,))
        con.executemany(
            "INSERT INTO precios (fecha, mercado, ciudad, grupo, producto, "
            "variedad_predominante, precio, var_pct) VALUES (?,?,?,?,?,?,?,?)",
            filas,
        )
        con.execute(
            "INSERT OR REPLACE INTO cargas VALUES (?,?,?,?,?,?,?)",
            (
                fecha, archivo, len(df), df["mercado"].nunique(), df["producto"].nunique(),
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
                " | ".join(advertencias) or None,
            ),
        )
    return len(df)


def mediana_filas_recientes(con: sqlite3.Connection, excluir: str | None = None, n: int = 10):
    filas = [
        r[0] for r in con.execute(
            "SELECT filas FROM cargas WHERE fecha != ? ORDER BY fecha DESC LIMIT ?",
            (excluir or "", n),
        )
    ]
    return float(pd.Series(filas).median()) if filas else None


def conocidos(con: sqlite3.Connection) -> tuple[set[str], set[str]]:
    mercados = {r[0] for r in con.execute("SELECT DISTINCT mercado FROM precios")}
    productos = {r[0] for r in con.execute("SELECT DISTINCT producto FROM precios")}
    return mercados, productos
