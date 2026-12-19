"""analisis.py — cálculos que usa la app (puros, sin Streamlit, probables desde la terminal)."""

from __future__ import annotations

import pandas as pd

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]


def comparar_plazas(df: pd.DataFrame, producto: str, fecha: str) -> pd.DataFrame:
    """Precio de un producto en cada plaza un día dado, de menor a mayor."""
    d = df[(df["producto"] == producto) & (df["fecha"] == fecha) & df["precio"].notna()]
    return d[["mercado", "precio", "var_pct"]].sort_values("precio").reset_index(drop=True)


def tabla_dia(df: pd.DataFrame, fecha: str) -> pd.DataFrame:
    """Producto (filas) × plaza (columnas) con el precio de un día."""
    d = df[(df["fecha"] == fecha) & df["precio"].notna()]
    return d.pivot_table(index=["grupo", "producto"], columns="mercado", values="precio", aggfunc="first")


def mayores_cambios(df: pd.DataFrame, fecha: str, n: int = 5) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Los n mayores aumentos y bajas del día según la variación que publica el DANE."""
    d = df[(df["fecha"] == fecha) & df["var_pct"].notna()][["mercado", "producto", "precio", "var_pct"]]
    return d.nlargest(n, "var_pct").reset_index(drop=True), d.nsmallest(n, "var_pct").reset_index(drop=True)


def ciclo_semanal(df: pd.DataFrame, producto: str | None = None, mercados: list[str] | None = None):
    """
    Índice relativo por día de la semana. Cada precio se divide por el promedio de su propia
    serie (plaza + producto) en esa semana ISO; así se compara cada plaza contra sí misma y
    no se mezclan niveles de precio distintos. Devuelve (tabla, n_semanas_usadas).
    Solo cuentan semanas con los cinco días hábiles de esa serie.
    """
    d = df[df["precio"].notna() & (df["precio"] > 0)].copy()
    if producto:
        d = d[d["producto"] == producto]
    if mercados:
        d = d[d["mercado"].isin(mercados)]
    if d.empty:
        return pd.DataFrame(columns=["dia", "indice", "n"]), 0
    f = pd.to_datetime(d["fecha"])
    d["anio_sem"] = f.dt.strftime("%G-%V")
    d["dow"] = f.dt.weekday
    d = d[d["dow"] < 5]
    claves = ["mercado", "producto", "anio_sem"]
    completas = d.groupby(claves)["dow"].transform("nunique") == 5
    d = d[completas]
    if d.empty:
        return pd.DataFrame(columns=["dia", "indice", "n"]), 0
    d["rel"] = d["precio"] / d.groupby(claves)["precio"].transform("mean")
    t = d.groupby("dow")["rel"].agg(indice="mean", n="count").reset_index()
    t["dia"] = t["dow"].map(dict(enumerate(DIAS)))
    return t[["dia", "indice", "n"]], d["anio_sem"].nunique()


def cobertura_por_mercado(df: pd.DataFrame) -> pd.DataFrame:
    """Para cada plaza: días con datos, productos promedio por día y % de repetidos/atípicos."""
    d = df[df["precio"].notna()]
    por_dia = d.groupby(["mercado", "fecha"])["producto"].nunique().reset_index()
    base = por_dia.groupby("mercado").agg(
        dias=("fecha", "nunique"), productos_por_dia=("producto", "mean")
    )
    if "repetido" in d.columns:
        base["pct_repetidos"] = d.groupby("mercado")["repetido"].mean() * 100
        base["pct_atipicos"] = d.groupby("mercado")["atipico"].mean() * 100
    return base.round(1).reset_index().sort_values("dias", ascending=False)
