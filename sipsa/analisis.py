"""analisis.py — cálculos y formatos que usa la app (puros, sin Streamlit, probables desde la terminal)."""

from __future__ import annotations

from datetime import date

import pandas as pd

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes"]
MESES_CORTOS = {
    1: "ene", 2: "feb", 3: "mar", 4: "abr", 5: "may", 6: "jun",
    7: "jul", 8: "ago", 9: "sep", 10: "oct", 11: "nov", 12: "dic",
}
MESES_LARGOS = {
    1: "enero", 2: "febrero", 3: "marzo", 4: "abril", 5: "mayo", 6: "junio",
    7: "julio", 8: "agosto", 9: "septiembre", 10: "octubre", 11: "noviembre", 12: "diciembre",
}

VENTANA_REF_DIAS = 30
MIN_DIAS_REF_30D = 10
UMBRAL_SEMAFORO = 0.10


def pesos(n, factor: float = 1.0) -> str:
    """Formato colombiano de pesos sin decimales ($1.033, -$500, —)."""
    if n is None or pd.isna(n):
        return "—"
    val = round(float(n) * factor)
    if val < 0:
        return "-$" + f"{abs(val):,}".replace(",", ".")
    return "$" + f"{val:,}".replace(",", ".")


def pct(n, signo: bool = True, decimales: int = 0) -> str:
    if n is None or pd.isna(n):
        return "—"
    fmt = f"{{:{'+' if signo else ''}.{decimales}f}}%"
    return fmt.format(float(n) * 100).replace(".", ",")


def fecha_bonita(fecha_iso: str, corta: bool = False) -> str:
    try:
        d = date.fromisoformat(str(fecha_iso)[:10])
    except ValueError:
        return str(fecha_iso)
    if corta:
        return f"{d.day} {MESES_CORTOS[d.month]} {d.year}"
    return f"{d.day} de {MESES_LARGOS[d.month]} de {d.year}"


def factor_unidad(unidad: str, peso_bulto: float = 50.0) -> tuple[float, str]:
    """Devuelve (factor multiplicador sobre $/kg, etiqueta legible)."""
    u = unidad.lower()
    if "libra" in u:
        return 0.5, "libra"
    if "bulto" in u:
        pb = float(peso_bulto)
        pb_txt = f"{int(pb)}" if pb.is_integer() else f"{pb:g}".replace(".", ",")
        return pb, f"bulto ({pb_txt} kg)"
    return 1.0, "kg"


def comparar_plazas(df: pd.DataFrame, producto: str, fecha: str) -> pd.DataFrame:
    """Precio de un producto en cada plaza un día dado, de menor a mayor."""
    d = df[(df["producto"] == producto) & (df["fecha"] == fecha) & df["precio"].notna()]
    return d[["mercado", "precio", "var_pct"]].sort_values("precio").reset_index(drop=True)


def comparar_plazas_vista(
    df: pd.DataFrame,
    producto: str,
    fecha: str,
    modo: str = "consumidor",
    mi_plaza: str | None = None,
    flete_kg: float = 0.0,
) -> pd.DataFrame:
    """
    Comparación enriquecida para los dos modos de uso:
    - consumidor: ordena de menor a mayor precio.
    - productor: descuenta flete_kg en plazas distintas a mi_plaza y ordena de mayor a menor valor neto.
    """
    base = comparar_plazas(df, producto, fecha)
    if base.empty:
        return pd.DataFrame(columns=["mercado", "precio", "var_pct", "flete_aplicado", "precio_neto"])
    out = base.copy()
    flete = max(0.0, float(flete_kg or 0.0))
    if modo == "productor":
        out["flete_aplicado"] = [
            0.0 if (mi_plaza and m == mi_plaza) else flete for m in out["mercado"]
        ]
        out["precio_neto"] = out["precio"] - out["flete_aplicado"]
        return out.sort_values(["precio_neto", "precio"], ascending=[False, False]).reset_index(drop=True)
    out["flete_aplicado"] = 0.0
    out["precio_neto"] = out["precio"]
    return out.sort_values("precio", ascending=True).reset_index(drop=True)


def tabla_dia(df: pd.DataFrame, fecha: str) -> pd.DataFrame:
    """Producto (filas) × plaza (columnas) con el precio de un día."""
    d = df[(df["fecha"] == fecha) & df["precio"].notna()]
    return d.pivot_table(index=["grupo", "producto"], columns="mercado", values="precio", aggfunc="first")


def mayores_cambios(
    df: pd.DataFrame,
    fecha: str,
    n: int = 5,
    mercado: str | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Los n mayores aumentos (> 0) y bajas (< 0) del día según la variación del DANE.
    Si se indica `mercado`, filtra solo a esa plaza.
    """
    d = df[(df["fecha"] == fecha) & df["var_pct"].notna()]
    if mercado:
        d = d[d["mercado"] == mercado]
    d = d[["mercado", "producto", "precio", "var_pct"]]
    sube = d[d["var_pct"] > 0].nlargest(n, "var_pct").reset_index(drop=True)
    baja = d[d["var_pct"] < 0].nsmallest(n, "var_pct").reset_index(drop=True)
    return sube, baja


def referencia_30d(
    df: pd.DataFrame,
    fecha: str,
    ventana_dias: int = VENTANA_REF_DIAS,
) -> pd.DataFrame:
    """
    Promedio y días observados por (mercado, producto) en los 30 días calendario
    anteriores a `fecha` (sin incluir el día seleccionado).
    """
    cols = ["mercado", "producto", "prom_30d", "n_dias_30d"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    f_ref = pd.Timestamp(fecha)
    f_ini = f_ref - pd.Timedelta(days=ventana_dias)
    fechas_dt = pd.to_datetime(df["fecha"])
    hist = df[(fechas_dt >= f_ini) & (fechas_dt < f_ref) & df["precio"].notna() & (df["precio"] > 0)]
    if hist.empty:
        return pd.DataFrame(columns=cols)
    return (
        hist.groupby(["mercado", "producto"], as_index=False)
        .agg(prom_30d=("precio", "mean"), n_dias_30d=("fecha", "nunique"))
    )


def clasificar_semaforo(
    precio_hoy: float | None,
    prom_30d: float | None,
    n_dias_30d: int | float | None,
    min_dias: int = MIN_DIAS_REF_30D,
    umbral: float = UMBRAL_SEMAFORO,
) -> dict:
    """Clasifica el precio de hoy como Barato / Normal / Caro frente a los últimos 30 días."""
    if precio_hoy is None or pd.isna(precio_hoy):
        return {"estado": "sin_dato", "etiqueta": "Sin dato hoy", "desv_pct": None, "n_dias": 0, "color": "gris"}
    n_dias = 0 if (n_dias_30d is None or pd.isna(n_dias_30d)) else int(n_dias_30d)
    if n_dias < min_dias or prom_30d is None or pd.isna(prom_30d) or float(prom_30d) <= 0:
        return {
            "estado": "sin_historia",
            "etiqueta": "Sin historia suficiente aún",
            "desv_pct": None,
            "n_dias": n_dias,
            "color": "gris",
        }
    desv = (float(precio_hoy) / float(prom_30d)) - 1.0
    if desv <= -umbral:
        return {"estado": "barato", "etiqueta": "Barato vs. último mes", "desv_pct": desv, "n_dias": n_dias, "color": "verde"}
    if desv >= umbral:
        return {"estado": "caro", "etiqueta": "Caro vs. último mes", "desv_pct": desv, "n_dias": n_dias, "color": "rojo"}
    return {"estado": "normal", "etiqueta": "Normal vs. último mes", "desv_pct": desv, "n_dias": n_dias, "color": "neutro"}


def resumen_titular(
    comp: pd.DataFrame,
    producto: str,
    fecha: str,
    modo: str = "consumidor",
    mi_plaza: str | None = None,
    flete_kg: float = 0.0,
    factor: float = 1.0,
    etiqueta_unidad: str = "kg",
) -> str:
    """Genera 1–2 frases en español sencillo respondiendo la pregunta principal del usuario."""
    f_txt = fecha_bonita(fecha)
    if comp.empty:
        return f"El {f_txt} ninguna plaza reportó **{producto}**."

    if len(comp) == 1:
        r = comp.iloc[0]
        return (
            f"El {f_txt} solo **{r['mercado']}** reportó **{producto}**: "
            f"**{pesos(r['precio'], factor)}** por {etiqueta_unidad}."
        )

    if modo == "productor":
        mejor = comp.iloc[0]
        flete = max(0.0, float(flete_kg or 0.0))
        fila_mi = comp[comp["mercado"] == mi_plaza] if mi_plaza else pd.DataFrame()

        if not fila_mi.empty:
            p_mi = float(fila_mi.iloc[0]["precio"])
            if mejor["mercado"] == mi_plaza:
                if flete > 0:
                    return (
                        f"El {f_txt}, descontando un flete de {pesos(flete, factor)}/{etiqueta_unidad} "
                        f"hacia otras plazas, **te conviene vender **{producto}** en {mi_plaza}** "
                        f"(**{pesos(p_mi, factor)}**/{etiqueta_unidad})."
                    )
                return (
                    f"El {f_txt}, **{mi_plaza}** es la plaza que mejor paga **{producto}**: "
                    f"**{pesos(p_mi, factor)}**/{etiqueta_unidad}."
                )
            ventaja = float(mejor["precio_neto"]) - p_mi
            if flete > 0:
                return (
                    f"El {f_txt}, descontando {pesos(flete, factor)}/{etiqueta_unidad} de flete, "
                    f"**conviene enviar {producto} a {mejor['mercado']}**: deja "
                    f"**{pesos(mejor['precio_neto'], factor)}**/{etiqueta_unidad} netos "
                    f"(**{pesos(ventaja, factor)} más** que vender en {mi_plaza} a {pesos(p_mi, factor)})."
                )
            return (
                f"El {f_txt}, la plaza que mejor paga **{producto}** es **{mejor['mercado']}** "
                f"(**{pesos(mejor['precio'], factor)}**/{etiqueta_unidad}), "
                f"{pesos(ventaja, factor)} más que en {mi_plaza} ({pesos(p_mi, factor)}). "
                "Ingresa el flete estimado para ver el neto."
            )

        nota_flete = f" netos (tras {pesos(flete, factor)}/{etiqueta_unidad} de flete)" if flete > 0 else ""
        nota_mi = f" **{mi_plaza}** no reportó este producto ese día." if mi_plaza else ""
        return (
            f"El {f_txt}, la plaza que mejor paga **{producto}** es **{mejor['mercado']}**: "
            f"**{pesos(mejor['precio_neto'], factor)}**/{etiqueta_unidad}{nota_flete}.{nota_mi}"
        )

    # Modo consumidor (comp ordenado de menor a mayor precio)
    barato, caro = comp.iloc[0], comp.iloc[-1]
    if barato["precio"] == caro["precio"]:
        texto = (
            f"El {f_txt}, **{producto}** cuesta lo mismo "
            f"(**{pesos(barato['precio'], factor)}**/{etiqueta_unidad}) en las {len(comp)} plazas con reporte."
        )
    else:
        diff = float(caro["precio"]) - float(barato["precio"])
        diff_pct = float(caro["precio"]) / float(barato["precio"]) - 1.0
        texto = (
            f"El {f_txt}, **{producto}** tiene **{pesos(diff, factor)} de diferencia por {etiqueta_unidad} "
            f"({pct(diff_pct, signo=False)})**: más barato en **{barato['mercado']}** "
            f"({pesos(barato['precio'], factor)}) y más caro en **{caro['mercado']}** "
            f"({pesos(caro['precio'], factor)})."
        )

    if mi_plaza:
        idx_mi = comp.index[comp["mercado"] == mi_plaza].tolist()
        if idx_mi:
            pos = idx_mi[0] + 1
            p_mi = comp.loc[idx_mi[0], "precio"]
            texto += (
                f" **{mi_plaza}** está en **{pesos(p_mi, factor)}**/{etiqueta_unidad} "
                f"(puesto {pos} de {len(comp)} de menor a mayor)."
            )
        else:
            texto += f" **{mi_plaza}** no reportó este producto ese día."
    return texto


def resumen_productos_dia(
    df: pd.DataFrame,
    fecha: str,
    ref_30d: pd.DataFrame,
    mi_plaza: str | None = None,
) -> pd.DataFrame:
    """Resumen compacto por producto para tarjetas móviles (sin truncar nombres ni perder el rango nacional)."""
    d = df[(df["fecha"] == fecha) & df["precio"].notna()].copy()
    if d.empty:
        return pd.DataFrame()

    idx_min = d.groupby("producto")["precio"].idxmin()
    idx_max = d.groupby("producto")["precio"].idxmax()

    mins = d.loc[idx_min, ["producto", "grupo", "precio", "mercado"]].rename(
        columns={"precio": "min_precio", "mercado": "min_mercado"}
    )
    maxs = d.loc[idx_max, ["producto", "precio", "mercado"]].rename(
        columns={"precio": "max_precio", "mercado": "max_mercado"}
    )
    conteo = d.groupby("producto", as_index=False).agg(n_plazas=("mercado", "nunique"))
    res = mins.merge(maxs, on="producto").merge(conteo, on="producto")

    if mi_plaza:
        mi = d[d["mercado"] == mi_plaza][["producto", "precio", "var_pct"]].rename(
            columns={"precio": "mi_precio", "var_pct": "mi_var_pct"}
        )
        res = res.merge(mi, on="producto", how="left")
        if not ref_30d.empty:
            ref_mi = ref_30d[ref_30d["mercado"] == mi_plaza][["producto", "prom_30d", "n_dias_30d"]]
            res = res.merge(ref_mi, on="producto", how="left")
        else:
            res["prom_30d"] = None
            res["n_dias_30d"] = 0
    else:
        res["mi_precio"] = None
        res["mi_var_pct"] = None
        res["prom_30d"] = None
        res["n_dias_30d"] = 0

    sems = [
        clasificar_semaforo(p, prom, n)
        for p, prom, n in zip(res["mi_precio"], res["prom_30d"], res["n_dias_30d"])
    ]
    res["semaforo_estado"] = [s["estado"] for s in sems]
    res["semaforo_etiqueta"] = [s["etiqueta"] for s in sems]
    res["semaforo_desv"] = [s["desv_pct"] for s in sems]
    res["semaforo_color"] = [s["color"] for s in sems]
    res["semaforo_n_dias"] = [s["n_dias"] for s in sems]
    return res.sort_values(["grupo", "producto"]).reset_index(drop=True)


def texto_whatsapp(
    fecha: str,
    producto: str,
    comp: pd.DataFrame,
    sube: pd.DataFrame,
    baja: pd.DataFrame,
    modo: str = "consumidor",
    mi_plaza: str | None = None,
    flete_kg: float = 0.0,
    factor: float = 1.0,
    etiqueta_unidad: str = "kg",
    sem_mi: dict | None = None,
    alcance_cambios: str = "todo el país",
) -> str:
    """Texto limpio listo para pegar en WhatsApp (sin dependencias externas)."""
    lineas = [
        f"*Precios SIPSA · {fecha_bonita(fecha, corta=True)}*",
        f"Producto: *{producto}* ({etiqueta_unidad})",
    ]
    if not comp.empty:
        fila_mi = comp[comp["mercado"] == mi_plaza] if mi_plaza else pd.DataFrame()
        if not fila_mi.empty:
            p_mi = fila_mi.iloc[0]["precio"]
            ref_kg = f" (ref. {pesos(p_mi)}/kg)" if factor != 1.0 else ""
            sem_txt = (
                f" · {sem_mi['etiqueta']}"
                if sem_mi and sem_mi["estado"] in ("barato", "normal", "caro")
                else ""
            )
            lineas.append(f"📍 {mi_plaza}: *{pesos(p_mi, factor)}*/{etiqueta_unidad}{ref_kg}{sem_txt}")
        elif mi_plaza:
            lineas.append(f"📍 {mi_plaza}: sin dato hoy")

        if modo == "productor":
            mejor = comp.iloc[0]
            if flete_kg > 0:
                lineas.append(
                    f"🚚 Mejor pago neto (flete {pesos(flete_kg, factor)}/{etiqueta_unidad}): "
                    f"{mejor['mercado']} ({pesos(mejor['precio_neto'], factor)}/{etiqueta_unidad})"
                )
            else:
                lineas.append(
                    f"💰 Mejor pago: {mejor['mercado']} ({pesos(mejor['precio'], factor)}/{etiqueta_unidad})"
                )
        else:
            barato, caro = comp.iloc[0], comp.iloc[-1]
            lineas.append(f"🟢 Más barato: {barato['mercado']} ({pesos(barato['precio'], factor)})")
            if len(comp) > 1:
                lineas.append(f"🔴 Más caro: {caro['mercado']} ({pesos(caro['precio'], factor)})")

    if not baja.empty:
        lineas.append("")
        lineas.append(f"▼ *Mayores bajas ({alcance_cambios}):*")
        for _, r in baja.head(3).iterrows():
            lineas.append(
                f"• {r['producto']} ({r['mercado']}): {pesos(r['precio'], factor)} ({pct(r['var_pct'])})"
            )
    if not sube.empty:
        lineas.append("")
        lineas.append(f"▲ *Mayores alzas ({alcance_cambios}):*")
        for _, r in sube.head(3).iterrows():
            lineas.append(
                f"• {r['producto']} ({r['mercado']}): {pesos(r['precio'], factor)} ({pct(r['var_pct'])})"
            )

    lineas.append("")
    lineas.append("_Precios mayoristas en central de abastos (no tienda ni finca). Fuente: DANE · SIPSA._")
    return "\n".join(lineas)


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
    return t[["dia", "indice", "n"]], int(d["anio_sem"].nunique())


def cobertura_por_mercado(df: pd.DataFrame) -> pd.DataFrame:
    """Para cada plaza: días con datos, productos promedio por día y % de repetidos/atípicos."""
    d = df[df["precio"].notna()]
    if d.empty:
        return pd.DataFrame(columns=["mercado", "dias", "productos_por_dia", "pct_repetidos", "pct_atipicos"])
    por_dia = d.groupby(["mercado", "fecha"])["producto"].nunique().reset_index()
    base = por_dia.groupby("mercado").agg(
        dias=("fecha", "nunique"), productos_por_dia=("producto", "mean")
    )
    if "repetido" in d.columns:
        base["pct_repetidos"] = d.groupby("mercado")["repetido"].mean() * 100
        base["pct_atipicos"] = d.groupby("mercado")["atipico"].mean() * 100
    return base.round(1).reset_index().sort_values("dias", ascending=False)
