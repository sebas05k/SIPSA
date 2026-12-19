"""consultas.py — lectura de la BD para la app (solo lectura, sin Streamlit)."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pandas as pd

from .calidad import marcar_calidad

RAIZ = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("SIPSA_DB", RAIZ / "datos" / "sipsa.db"))


def db_valida() -> tuple[bool, str]:
    """Comprueba que exista y que sea de verdad una BD SQLite (no vacía, no un puntero LFS)."""
    if not DB_PATH.exists():
        return False, "no existe"
    with open(DB_PATH, "rb") as f:
        cabecera = f.read(16)
    if cabecera != b"SQLite format 3\x00":
        return False, f"existe pero no es una base SQLite (pesa {DB_PATH.stat().st_size} bytes)"
    return True, "ok"


def db_version() -> float:
    return DB_PATH.stat().st_mtime if DB_PATH.exists() else 0.0


def _conectar() -> sqlite3.Connection:
    # solo lectura e inmutable: no crea archivos -wal/-shm en el servidor
    return sqlite3.connect(DB_PATH.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)


def cargar_precios() -> pd.DataFrame:
    con = _conectar()
    try:
        df = pd.read_sql_query("SELECT * FROM precios ORDER BY fecha", con)
    finally:
        con.close()
    if df.empty:
        return df
    return marcar_calidad(df)


def cargar_cargas() -> pd.DataFrame:
    con = _conectar()
    try:
        return pd.read_sql_query("SELECT * FROM cargas ORDER BY fecha DESC", con)
    finally:
        con.close()
