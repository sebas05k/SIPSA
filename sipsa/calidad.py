"""
calidad.py — marcas de calidad sobre los precios. Marcan, nunca borran.

repetido : el mismo precio 3 o más días seguidos en la misma serie
           (plaza + producto). Se marcan desde el tercer día repetido.
           Suele indicar un precio arrastrado y no una cotización nueva.
atipico  : salto de precio muy grande frente a la propia historia de la serie
           (puntaje robusto con MAD sobre log-retornos > 5) y de al menos 15 %.
           Sin el piso del 15 %, una serie casi plana tiene MAD ≈ 0 y marcaría
           variaciones de 1 % como anomalías.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

CLAVE_SERIE = ["mercado", "producto"]
MIN_OBS_ATIPICOS = 8
Z_ATIPICO = 5.0
PISO_RELATIVO = 0.15


def marcar_calidad(df: pd.DataFrame) -> pd.DataFrame:
    """Devuelve una copia de df (columnas fecha, mercado, producto, precio) con repetido y atipico."""
    out = df.sort_values(CLAVE_SERIE + ["fecha"]).copy()
    out["repetido"] = False
    out["atipico"] = False

    obs = out["precio"].notna() & (out["precio"] > 0)
    o = out[obs]
    if o.empty:
        return out.sort_index()

    g = o.groupby(CLAVE_SERIE, sort=False)["precio"]

    # --- precios repetidos: posición dentro de cada racha de precios iguales
    cambia = g.transform(lambda s: s.ne(s.shift()).cumsum())
    pos = o.groupby(CLAVE_SERIE + [cambia], sort=False).cumcount()
    out.loc[o.index, "repetido"] = (pos >= 2).to_numpy()

    # --- atípicos: z robusto sobre log-retornos, solo en series con suficiente historia
    logret = g.transform(lambda s: np.log(s / s.shift()))
    mediana = logret.groupby([o["mercado"], o["producto"]], sort=False).transform("median")
    mad = (logret - mediana).abs().groupby([o["mercado"], o["producto"]], sort=False).transform("median")
    n_obs = g.transform("count")
    z = 0.6745 * (logret - mediana) / mad.replace(0, np.nan)
    cambio_rel = (np.exp(logret) - 1).abs()
    atipico = (z.abs() > Z_ATIPICO) & (cambio_rel >= PISO_RELATIVO) & (n_obs >= MIN_OBS_ATIPICOS)
    out.loc[o.index, "atipico"] = atipico.fillna(False).to_numpy()

    return out.sort_index()
