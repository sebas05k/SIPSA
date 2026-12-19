"""
app.py — Precios mayoristas de alimentos en Colombia (SIPSA · DANE).

Ejecutar en local:   streamlit run app.py
"""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from sipsa import analisis, consultas

st.set_page_config(page_title="Precios mayoristas · SIPSA", page_icon="🥬", layout="wide")

VERDE, ROJO, GRIS = "#2E7D32", "#C62828", "#B0BEC5"

# ── Verificación de la base de datos ─────────────────────────────────────────
_ok, _motivo = consultas.db_valida()
if not _ok:
    st.error(f"No puedo usar la base `datos/sipsa.db`: {_motivo}.")
    st.markdown(
        "Comprueba en GitHub que **`datos/sipsa.db`** esté en el repositorio y pese más de unos pocos bytes. "
        "Si falta, súbelo con `git add -f datos/sipsa.db`, haz commit y push."
    )
    st.stop()

V = consultas.db_version()


@st.cache_data(show_spinner="Cargando precios…")
def _precios(v):
    return consultas.cargar_precios()


@st.cache_data(show_spinner=False)
def _cargas(v):
    return consultas.cargar_cargas()


def pesos(n) -> str:
    return "—" if n is None or pd.isna(n) else "$" + f"{n:,.0f}".replace(",", ".")


def pct(n, signo=True) -> str:
    if n is None or pd.isna(n):
        return "—"
    return (f"{n * 100:+.0f}%" if signo else f"{n * 100:.0f}%").replace(".", ",")


df = _precios(V)
if df.empty:
    st.warning("La base de datos está vacía. Ejecuta `python scripts/actualizar.py` para cargar precios.")
    st.stop()

fechas = sorted(df["fecha"].unique())
productos = sorted(df["producto"].unique())
cobertura = df[df["precio"].notna()].groupby("mercado")["fecha"].nunique().sort_values(ascending=False)
mercados_todos = cobertura.index.tolist()

# ── Barra lateral ────────────────────────────────────────────────────────────
st.sidebar.title("🥬 Precios SIPSA")
st.sidebar.caption("Mercados mayoristas de Colombia · $/kg")

producto = st.sidebar.selectbox(
    "Producto", productos, index=productos.index("Papa negra") if "Papa negra" in productos else 0
)

por_defecto = [m for m in mercados_todos if "Corabastos" in m] + [m for m in mercados_todos if "Corabastos" not in m]
mercados_sel = st.sidebar.multiselect("Plazas (para evolución y ciclo)", mercados_todos, default=por_defecto[:4])

rango = st.sidebar.date_input(
    "Rango de fechas",
    value=(pd.Timestamp(fechas[0]).date(), pd.Timestamp(fechas[-1]).date()),
    min_value=pd.Timestamp(fechas[0]).date(),
    max_value=pd.Timestamp(fechas[-1]).date(),
)
f_ini, f_fin = (rango[0], rango[-1]) if isinstance(rango, (list, tuple)) and len(rango) else (rango, rango)
f_ini, f_fin = str(f_ini), str(f_fin)

st.sidebar.divider()
st.sidebar.caption(
    f"{len(fechas)} días de datos · último: {fechas[-1]}  \n"
    "Fuente: DANE, Sistema de Información de Precios y Abastecimiento del Sector Agropecuario (SIPSA)."
)

st.title(f"{producto}")
st.caption(f"Grupo: {df.loc[df['producto'] == producto, 'grupo'].iloc[0]}")

tab_cmp, tab_evo, tab_ciclo, tab_cal = st.tabs(
    ["📍 Comparar plazas", "📈 Evolución", "📅 Ciclo semanal", "🔎 Calidad de datos"]
)

# ═════════════════════════ Comparar plazas ═══════════════════════════════════
with tab_cmp:
    fecha_cmp = st.selectbox("Día", fechas[::-1], index=0)
    comp = analisis.comparar_plazas(df, producto, fecha_cmp)
    if comp.empty:
        st.info("Ninguna plaza reportó este producto ese día.")
    else:
        barato, caro = comp.iloc[0], comp.iloc[-1]
        c1, c2, c3 = st.columns(3)
        c1.metric("Más barato", pesos(barato["precio"]), help=barato["mercado"])
        c2.metric("Más caro", pesos(caro["precio"]), help=caro["mercado"])
        c3.metric("Diferencia", pct(caro["precio"] / barato["precio"] - 1, signo=False),
                  help="Qué tanto más caro es la plaza más cara frente a la más barata")
        st.caption(f"Más barato: {barato['mercado']} · Más caro: {caro['mercado']} · {len(comp)} plazas con dato")

        colores = [VERDE if "Corabastos" in m else GRIS for m in comp["mercado"]]
        fig = go.Figure(go.Bar(
            x=comp["precio"], y=comp["mercado"], orientation="h", marker_color=colores,
            text=[pesos(p) for p in comp["precio"]], textposition="outside",
            hovertemplate="%{y}<br>%{text}<extra></extra>",
        ))
        fig.update_layout(height=max(260, 34 * len(comp)), margin=dict(l=0, r=60, t=10, b=0),
                          xaxis_title="$/kg", yaxis=dict(autorange="reversed"))
        st.plotly_chart(fig)

    st.markdown(f"**Mayores cambios del {fecha_cmp}** (variación que publica el DANE frente al día de mercado anterior)")
    sube, baja = analisis.mayores_cambios(df, fecha_cmp)
    a, b = st.columns(2)
    for col, titulo, t in ((a, "▲ Suben", sube), (b, "▼ Bajan", baja)):
        col.markdown(f"**{titulo}**")
        col.dataframe(
            t.assign(var_pct=t["var_pct"] * 100),
            hide_index=True,
            column_config={
                "mercado": "Plaza", "producto": "Producto",
                "precio": st.column_config.NumberColumn("Precio", format="$%.0f"),
                "var_pct": st.column_config.NumberColumn("Variación", format="%+.0f%%"),
            },
        )

    st.markdown(f"**Todos los productos · {fecha_cmp}** ($/kg)")
    tabla = analisis.tabla_dia(df, fecha_cmp).reset_index()
    st.dataframe(tabla, hide_index=True,
                 column_config={c: st.column_config.NumberColumn(c, format="$%.0f")
                                for c in tabla.columns if c not in ("grupo", "producto")})
    st.download_button("⬇️ Descargar CSV del día", tabla.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"sipsa_{fecha_cmp}.csv", mime="text/csv")

# ═════════════════════════ Evolución ═════════════════════════════════════════
with tab_evo:
    sel = df[(df["producto"] == producto) & df["mercado"].isin(mercados_sel)
             & df["fecha"].between(f_ini, f_fin) & df["precio"].notna()]
    if not mercados_sel:
        st.info("Elige al menos una plaza en la barra lateral.")
    elif sel["fecha"].nunique() < 2:
        st.info("Hay un solo día de datos en este rango. La gráfica aparece cuando haya al menos dos.")
    else:
        fig = px.line(sel, x="fecha", y="precio", color="mercado", markers=True,
                      labels={"fecha": "", "precio": "$/kg", "mercado": "Plaza"})
        marcados = sel[sel["repetido"] | sel["atipico"]]
        if not marcados.empty:
            fig.add_trace(go.Scatter(
                x=marcados["fecha"], y=marcados["precio"], mode="markers", name="Dato dudoso",
                marker=dict(symbol="x", size=10, color=ROJO),
                hovertemplate="%{x}<br>$%{y:,.0f}<br>repetido o atípico<extra></extra>",
            ))
        fig.update_layout(height=430, margin=dict(l=0, r=0, t=10, b=0), hovermode="x unified",
                          legend=dict(orientation="h", y=1.1, x=0))
        st.plotly_chart(fig)
        st.caption("Las ✕ rojas marcan precios repetidos 3+ días o saltos muy atípicos. "
                   "No se borran: puedes revisarlos antes de sacar conclusiones.")
        st.download_button("⬇️ Descargar serie (CSV)", sel.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"sipsa_{producto.lower().replace(' ', '_')}.csv", mime="text/csv")

# ═════════════════════════ Ciclo semanal ═════════════════════════════════════
with tab_ciclo:
    alcance = st.radio("Calcular con", ["Este producto", "Todos los productos"], horizontal=True)
    ciclo, semanas = analisis.ciclo_semanal(
        df, producto if alcance == "Este producto" else None, mercados_sel or None
    )
    if semanas < 3:
        st.info(
            "Para estimar el ciclo semanal necesito al menos 3 semanas completas (lunes a viernes) "
            f"de la misma plaza y producto. Ahora hay {semanas}. Carga más historia con "
            "`python scripts/actualizar.py --desde AAAA-MM-DD`."
        )
    else:
        ciclo["desviacion"] = (ciclo["indice"] - 1) * 100
        fig = go.Figure(go.Bar(
            x=ciclo["dia"], y=ciclo["desviacion"],
            marker_color=[VERDE if v >= 0 else ROJO for v in ciclo["desviacion"]],
            text=[f"{v:+.1f}%".replace(".", ",") for v in ciclo["desviacion"]], textposition="outside",
        ))
        fig.update_layout(height=360, margin=dict(l=0, r=0, t=10, b=0),
                          yaxis=dict(title="% frente al promedio de la semana", ticksuffix="%"))
        st.plotly_chart(fig)
        st.caption(
            f"Cada precio se compara con el promedio de su propia plaza y producto esa semana. "
            f"Basado en {semanas} semanas completas. Es descriptivo: no garantiza que el patrón se repita."
        )

# ═════════════════════════ Calidad de datos ══════════════════════════════════
with tab_cal:
    st.markdown("**Cobertura por plaza**")
    cob = analisis.cobertura_por_mercado(df)
    st.dataframe(cob, hide_index=True, column_config={
        "mercado": "Plaza", "dias": "Días con datos",
        "productos_por_dia": st.column_config.NumberColumn("Productos por día", format="%.1f"),
        "pct_repetidos": st.column_config.NumberColumn("% repetidos", format="%.1f%%"),
        "pct_atipicos": st.column_config.NumberColumn("% atípicos", format="%.1f%%"),
    })
    st.markdown("**Cargas del pipeline**")
    st.dataframe(_cargas(V), hide_index=True, column_config={
        "fecha": "Día", "archivo": "Archivo", "filas": "Filas", "mercados": "Plazas",
        "productos": "Productos", "cargado_en": "Cargado (UTC)", "advertencias": "Avisos",
    })
