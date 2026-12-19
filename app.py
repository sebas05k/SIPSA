"""
app.py — Precios mayoristas de alimentos en Colombia (SIPSA · DANE).

Ejecutar en local:   streamlit run app.py
"""

from __future__ import annotations

import html
from datetime import timedelta, timezone

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from sipsa import analisis, consultas

st.set_page_config(page_title="Precios mayoristas · SIPSA", page_icon="🥬", layout="wide")

# Paleta alineada con .streamlit/config.toml (#2E7D32)
VERDE = "#2E7D32"
VERDE_ALT = "#66BB6A"
VERDE_CLARO = "#E8F5E9"
ROJO = "#C62828"
ROJO_CLARO = "#FFEBEE"
GRIS = "#B0BEC5"
GRIS_TEXTO = "#4F5D52"
BORDE = "#D7E2D7"
TZ_BOGOTA = timezone(timedelta(hours=-5))

st.markdown(
    f"""
    <style>
      /* Refuerzo visual de la paleta verde incluso si .streamlit/config.toml no se cargó */
      button[data-baseweb="tab"][aria-selected="true"] {{
        color: {VERDE} !important;
        border-bottom-color: {VERDE} !important;
      }}
      div[data-baseweb="tab-highlight"] {{
        background-color: {VERDE} !important;
      }}
      span[data-baseweb="tag"] {{
        background-color: {VERDE} !important;
      }}
      .sipsa-nota {{
        background: #F4F7F4;
        border-left: 4px solid {VERDE};
        padding: 0.6rem 0.9rem;
        border-radius: 6px;
        font-size: 0.92rem;
        color: #243326;
        margin: 0.25rem 0 0.9rem 0;
      }}
      .sipsa-titular {{
        background: {VERDE_CLARO};
        border: 1px solid #C8E6C9;
        border-left: 5px solid {VERDE};
        padding: 0.85rem 1rem;
        border-radius: 8px;
        font-size: 1.05rem;
        line-height: 1.45;
        color: #1B2E1E;
        margin: 0.4rem 0 1rem 0;
      }}
      .sipsa-card {{
        background: #FFFFFF;
        border: 1px solid {BORDE};
        border-radius: 10px;
        padding: 0.85rem 0.95rem;
        height: 100%;
        margin-bottom: 0.5rem;
      }}
      .sipsa-card-verde {{
        border-color: {VERDE};
        border-top: 4px solid {VERDE};
      }}
      .sipsa-card-label {{
        font-size: 0.82rem;
        font-weight: 600;
        color: {GRIS_TEXTO};
        text-transform: uppercase;
        letter-spacing: 0.02em;
      }}
      .sipsa-card-val {{
        font-size: 1.65rem;
        font-weight: 700;
        color: #142216;
        margin: 0.15rem 0;
        line-height: 1.15;
      }}
      .sipsa-card-sub {{
        font-size: 0.9rem;
        color: #263829;
        font-weight: 600;
        line-height: 1.25;
      }}
      .sipsa-card-meta {{
        font-size: 0.8rem;
        color: {GRIS_TEXTO};
        margin-top: 0.25rem;
      }}
      .sipsa-badge {{
        display: inline-block;
        padding: 0.14rem 0.5rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        margin-top: 0.28rem;
      }}
      .sipsa-badge-verde {{ background: {VERDE_CLARO}; color: {VERDE}; }}
      .sipsa-badge-rojo  {{ background: {ROJO_CLARO}; color: {ROJO}; }}
      .sipsa-badge-neutro {{ background: #ECEFF1; color: #37474F; }}
      .sipsa-badge-gris  {{ background: #F1F3F4; color: #5F6368; }}
      .sipsa-grid {{
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(275px, 1fr));
        gap: 0.7rem;
        margin-top: 0.5rem;
      }}
      .sipsa-prod-card {{
        background: #FFFFFF;
        border: 1px solid {BORDE};
        border-radius: 10px;
        padding: 0.8rem 0.95rem;
      }}
      .sipsa-prod-top {{
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        gap: 0.5rem;
      }}
      .sipsa-prod-name {{
        font-size: 1rem;
        font-weight: 700;
        color: #162418;
        line-height: 1.25;
        word-break: break-word;
      }}
      .sipsa-prod-group {{
        font-size: 0.78rem;
        color: {GRIS_TEXTO};
        margin-bottom: 0.35rem;
      }}
      .sipsa-prod-price {{
        font-size: 1.22rem;
        font-weight: 700;
        color: {VERDE};
        white-space: nowrap;
      }}
      .sipsa-prod-rango {{
        font-size: 0.83rem;
        color: #334336;
        margin-top: 0.4rem;
        line-height: 1.35;
      }}
    </style>
    """,
    unsafe_allow_html=True,
)


def _card_html(label: str, valor: str, sub: str, meta: str = "", badge: str = "", badge_cls: str = "gris", destacada: bool = False) -> str:
    cls = "sipsa-card sipsa-card-verde" if destacada else "sipsa-card"
    meta_html = f"<div class='sipsa-card-meta'>{html.escape(meta)}</div>" if meta else ""
    badge_html = f"<span class='sipsa-badge sipsa-badge-{badge_cls}'>{html.escape(badge)}</span>" if badge else ""
    return (
        f"<div class='{cls}'>"
        f"<div class='sipsa-card-label'>{html.escape(label)}</div>"
        f"<div class='sipsa-card-val'>{html.escape(valor)}</div>"
        f"<div class='sipsa-card-sub'>{html.escape(sub)}</div>"
        f"{meta_html}{badge_html}</div>"
    )


def _hora_bogota(ts_iso: str | None) -> str:
    if not ts_iso or pd.isna(ts_iso):
        return "—"
    try:
        dt = pd.Timestamp(ts_iso)
        if dt.tzinfo is None:
            dt = dt.tz_localize("UTC")
        return dt.tz_convert(TZ_BOGOTA).strftime("%d/%m/%Y %I:%M %p")
    except Exception:
        return str(ts_iso)


def _tabla_cambios_formateada(t: pd.DataFrame, factor: float, etiqueta_unidad: str) -> pd.DataFrame:
    if t.empty:
        return pd.DataFrame(columns=["Plaza", "Producto", f"Precio / {etiqueta_unidad}", "Cambio"])
    out = pd.DataFrame({
        "Plaza": t["mercado"],
        "Producto": t["producto"],
        f"Precio / {etiqueta_unidad}": [analisis.pesos(p, factor) for p in t["precio"]],
    })
    if factor != 1.0:
        out["Ref. $/kg"] = [analisis.pesos(p) for p in t["precio"]]
    out["Cambio"] = [analisis.pct(v) for v in t["var_pct"]]
    return out


# ── Verificación de la base de datos ─────────────────────────────────────────
_ok, _motivo = consultas.db_valida()
if not _ok:
    st.error("No se pudo abrir la información de precios en este momento.")
    with st.expander("Detalle técnico"):
        st.write(f"`datos/sipsa.db`: {_motivo}")
    st.stop()

V = consultas.db_version()


@st.cache_data(show_spinner="Cargando precios…")
def _precios(v):
    return consultas.cargar_precios()


@st.cache_data(show_spinner=False)
def _cargas(v):
    return consultas.cargar_cargas()


df = _precios(V)
if df.empty:
    st.info("Todavía no hay precios cargados para mostrar.")
    st.stop()

fechas = sorted(df["fecha"].unique())
productos = sorted(df["producto"].unique())
cobertura = df[df["precio"].notna()].groupby("mercado")["fecha"].nunique().sort_values(ascending=False)
mercados_todos = cobertura.index.tolist()
mercados_orden = (
    [m for m in mercados_todos if "Corabastos" in m]
    + [m for m in mercados_todos if "Corabastos" not in m]
)

# ── Encabezado y expectativa ─────────────────────────────────────────────────
st.title("🥬 Precios mayoristas · SIPSA")
st.markdown(
    "<div class='sipsa-nota'>"
    "<strong>¿Qué estás viendo?</strong> Precios mayoristas diarios de alimentos frescos en centrales de abastos "
    "(<em>no</em> son precios de supermercado ni de tienda, ni lo que pagan en finca). "
    "Fuente oficial: DANE · SIPSA."
    "</div>",
    unsafe_allow_html=True,
)

# ── Controles principales (visibles sin abrir barra lateral en celular) ──────
modo_label = st.radio(
    "¿Cómo quieres consultar hoy?",
    ["🛒 Consumidor (busco ahorrar)", "🚚 Productor o comerciante (busco vender mejor)"],
    horizontal=True,
)
modo = "productor" if "Productor" in modo_label else "consumidor"

c_plaza, c_prod, c_dia, c_uni = st.columns([1.3, 1.3, 1, 1])
mi_plaza = c_plaza.selectbox("Mi plaza", mercados_orden, index=0)
producto = c_prod.selectbox(
    "Producto", productos, index=productos.index("Papa negra") if "Papa negra" in productos else 0
)
fecha_cmp = c_dia.selectbox(
    "Día", fechas[::-1], index=0, format_func=lambda f: analisis.fecha_bonita(f, corta=True)
)
unidad_sel = c_uni.selectbox("Unidad", ["Kilo (1 kg)", "Libra (500 g)", "Bulto"], index=0)

peso_bulto = 50.0
flete_kg = 0.0
extra_cols = st.columns(2)
if unidad_sel == "Bulto":
    peso_bulto = extra_cols[0].number_input(
        "Peso del bulto (kg)",
        min_value=1,
        max_value=200,
        value=50,
        step=1,
        help="No pesa igual un bulto de papa (usualmente 50 kg) que uno de cebolla o frutas. Ajusta a tu caso.",
    )
if modo == "productor":
    flete_kg = extra_cols[1 if unidad_sel == "Bulto" else 0].number_input(
        "Flete estimado ($/kg hacia otras plazas)",
        min_value=0,
        max_value=50000,
        value=0,
        step=50,
        help="Se resta al precio de las demás plazas para calcular tu valor neto. En «Mi plaza» no se descuenta.",
    )

factor, etiqueta_unidad = analisis.factor_unidad(unidad_sel, peso_bulto)

# ── Barra lateral (filtros secundarios y resumen limpio) ─────────────────────
st.sidebar.title("⚙️ Filtros de gráficas")
default_sel = [mi_plaza] + [m for m in mercados_orden if m != mi_plaza]
mercados_sel = st.sidebar.multiselect(
    "Plazas para evolución y ciclo semanal", mercados_orden, default=default_sel[:4]
)
rango = st.sidebar.date_input(
    "Rango de fechas (evolución)",
    value=(pd.Timestamp(fechas[0]).date(), pd.Timestamp(fechas[-1]).date()),
    min_value=pd.Timestamp(fechas[0]).date(),
    max_value=pd.Timestamp(fechas[-1]).date(),
)
f_ini, f_fin = (rango[0], rango[-1]) if isinstance(rango, (list, tuple)) and len(rango) else (rango, rango)
f_ini, f_fin = str(f_ini), str(f_fin)

st.sidebar.divider()
etiqueta_dias = "1 día de datos" if len(fechas) == 1 else f"{len(fechas)} días de datos"
st.sidebar.caption(
    f"{etiqueta_dias} · último: {analisis.fecha_bonita(fechas[-1], corta=True)}  \n"
    "Fuente: DANE, Sistema de Información de Precios y Abastecimiento del Sector Agropecuario (SIPSA)."
)

# Cálculos base del día seleccionado
ref_30d = analisis.referencia_30d(df, fecha_cmp)
comp = analisis.comparar_plazas_vista(df, producto, fecha_cmp, modo=modo, mi_plaza=mi_plaza, flete_kg=flete_kg)
grupo_prod = df.loc[df["producto"] == producto, "grupo"].iloc[0]

st.subheader(f"{producto}")
st.caption(
    f"Grupo: {grupo_prod} · Mostrando precios por **{etiqueta_unidad}**"
    + (" (con referencia en $/kg)" if factor != 1.0 else "")
)

tab_cmp, tab_evo, tab_ciclo = st.tabs(["📍 Hoy", "📈 Evolución", "📅 Ciclo semanal"])

# ═════════════════════════ HOY ═══════════════════════════════════════════════
with tab_cmp:
    titular = analisis.resumen_titular(
        comp, producto, fecha_cmp, modo=modo, mi_plaza=mi_plaza,
        flete_kg=flete_kg, factor=factor, etiqueta_unidad=etiqueta_unidad,
    )
    st.markdown(f"<div class='sipsa-titular'>{titular.replace('**', '<strong>', 1) if False else ''}</div>", unsafe_allow_html=True) if False else None
    # Convertimos **negritas** simples de forma segura con html.escape
    _titular_esc = html.escape(titular)
    while "**" in _titular_esc:
        _titular_esc = _titular_esc.replace("**", "<strong>", 1)
        if "**" in _titular_esc:
            _titular_esc = _titular_esc.replace("**", "</strong>", 1)
    st.markdown(f"<div class='sipsa-titular'>{_titular_esc}</div>", unsafe_allow_html=True)

    # Buscar semáforo 30 días en mi_plaza para el producto elegido
    fila_mi = comp[comp["mercado"] == mi_plaza] if not comp.empty else pd.DataFrame()
    p_mi_kg = float(fila_mi.iloc[0]["precio"]) if not fila_mi.empty else None
    ref_mi_row = ref_30d[(ref_30d["mercado"] == mi_plaza) & (ref_30d["producto"] == producto)]
    prom_mi = float(ref_mi_row.iloc[0]["prom_30d"]) if not ref_mi_row.empty else None
    ndias_mi = int(ref_mi_row.iloc[0]["n_dias_30d"]) if not ref_mi_row.empty else 0
    sem_mi = analisis.clasificar_semaforo(p_mi_kg, prom_mi, ndias_mi)
    badge_mi = (
        f"{sem_mi['etiqueta']} ({analisis.pct(sem_mi['desv_pct'])})"
        if sem_mi["estado"] in ("barato", "normal", "caro")
        else (f"{sem_mi['etiqueta']} ({ndias_mi}/{analisis.MIN_DIAS_REF_30D} días)" if sem_mi["estado"] == "sin_historia" else "Sin dato hoy")
    )

    if comp.empty:
        st.info("Ninguna plaza reportó este producto ese día.")
    else:
        c1, c2, c3, c4 = st.columns(4)
        meta_mi = f"Ref.: {analisis.pesos(p_mi_kg)}/kg" if (p_mi_kg is not None and factor != 1.0) else ""
        with c1:
            st.markdown(
                _card_html(
                    "En tu plaza" if modo == "consumidor" else "Venta cercana (sin flete)",
                    analisis.pesos(p_mi_kg, factor) if p_mi_kg is not None else "—",
                    mi_plaza,
                    meta=meta_mi,
                    badge=badge_mi,
                    badge_cls=sem_mi["color"],
                    destacada=True,
                ),
                unsafe_allow_html=True,
            )

        if modo == "consumidor":
            barato, caro = comp.iloc[0], comp.iloc[-1]
            diff_kg = float(caro["precio"]) - float(barato["precio"])
            diff_pct = float(caro["precio"]) / float(barato["precio"]) - 1.0
            with c2:
                st.markdown(
                    _card_html(
                        "Más barato",
                        analisis.pesos(barato["precio"], factor),
                        barato["mercado"],
                        meta=f"Ref.: {analisis.pesos(barato['precio'])}/kg" if factor != 1.0 else f"Entre {len(comp)} plazas",
                    ),
                    unsafe_allow_html=True,
                )
            with c3:
                st.markdown(
                    _card_html(
                        "Más caro",
                        analisis.pesos(caro["precio"], factor),
                        caro["mercado"],
                        meta=f"Ref.: {analisis.pesos(caro['precio'])}/kg" if factor != 1.0 else f"Entre {len(comp)} plazas",
                    ),
                    unsafe_allow_html=True,
                )
            with c4:
                st.markdown(
                    _card_html(
                        "Diferencia",
                        analisis.pct(diff_pct, signo=False),
                        f"{analisis.pesos(diff_kg, factor)} por {etiqueta_unidad}",
                        meta="Entre la plaza más cara y la más barata",
                    ),
                    unsafe_allow_html=True,
                )
        else:
            mejor = comp.iloc[0]
            bajo = comp.iloc[-1]
            meta_mejor = (
                f"Bruto: {analisis.pesos(mejor['precio'], factor)} · Flete: {analisis.pesos(mejor['flete_aplicado'], factor)}"
                if mejor["flete_aplicado"] > 0
                else (f"Ref.: {analisis.pesos(mejor['precio'])}/kg" if factor != 1.0 else "Sin flete aplicado")
            )
            with c2:
                st.markdown(
                    _card_html(
                        "Mejor pago neto" if flete_kg > 0 else "Mejor pago",
                        analisis.pesos(mejor["precio_neto"], factor),
                        mejor["mercado"],
                        meta=meta_mejor,
                    ),
                    unsafe_allow_html=True,
                )
            with c3:
                if p_mi_kg is not None:
                    ventaja = float(mejor["precio_neto"]) - p_mi_kg
                    veredicto = (
                        "Conviene enviar allá" if (mejor["mercado"] != mi_plaza and ventaja > 0)
                        else "Conviene vender cerca"
                    )
                    st.markdown(
                        _card_html(
                            "Frente a tu plaza",
                            analisis.pesos(ventaja, factor),
                            veredicto,
                            meta=f"Comparado contra {mi_plaza}",
                            badge=veredicto,
                            badge_cls="verde" if ventaja > 0 else "neutro",
                        ),
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(
                        _card_html("Frente a tu plaza", "—", f"{mi_plaza} sin dato", meta="No reportó este producto hoy"),
                        unsafe_allow_html=True,
                    )
            with c4:
                st.markdown(
                    _card_html(
                        "Pago más bajo neto" if flete_kg > 0 else "Pago más bajo",
                        analisis.pesos(bajo["precio_neto"], factor),
                        bajo["mercado"],
                        meta=f"Bruto: {analisis.pesos(bajo['precio'], factor)}" if bajo["flete_aplicado"] > 0 else "",
                    ),
                    unsafe_allow_html=True,
                )

        # Gráfica de barras horizontales
        columna_val = "precio_neto" if modo == "productor" else "precio"
        colores = []
        for idx, m in enumerate(comp["mercado"]):
            if m == mi_plaza:
                colores.append(VERDE)
            elif modo == "productor" and idx == 0:
                colores.append(VERDE_ALT)
            else:
                colores.append(GRIS)

        valores_barra = [float(v) * factor for v in comp[columna_val]]
        etiquetas_barra = [analisis.pesos(v, factor) for v in comp[columna_val]]
        hover_extra = [
            f"{m}<br><b>{analisis.pesos(v, factor)}/{etiqueta_unidad}</b>"
            + (f"<br>Ref.: {analisis.pesos(p)}/kg" if factor != 1.0 else "")
            + (f"<br>Bruto: {analisis.pesos(p, factor)} · Flete: {analisis.pesos(fl, factor)}" if fl > 0 else "")
            for m, v, p, fl in zip(comp["mercado"], comp[columna_val], comp["precio"], comp["flete_aplicado"])
        ]

        fig = go.Figure(go.Bar(
            x=valores_barra,
            y=comp["mercado"],
            orientation="h",
            marker_color=colores,
            text=etiquetas_barra,
            textposition="outside",
            hovertext=hover_extra,
            hovertemplate="%{hovertext}<extra></extra>",
        ))
        x_titulo = f"$/{etiqueta_unidad}" + (" (neto estimado)" if (modo == "productor" and flete_kg > 0) else "")
        fig.update_layout(
            height=max(270, 34 * len(comp)),
            margin=dict(l=0, r=85, t=14, b=0),
            xaxis_title=x_titulo,
            yaxis=dict(autorange="reversed"),
            separators=",.",
            xaxis=dict(tickprefix="$", tickformat=",.0f"),
        )
        st.plotly_chart(fig)
        st.caption(
            f"Barra verde oscuro: tu plaza ({mi_plaza}). "
            + ("Barra verde claro: mejor destino neto estimado. " if modo == "productor" else "")
            + "Semáforo de 30 días (sin contar el día elegido): **Barato** si está ≥10 % abajo del promedio, "
            "**Normal** dentro de ±10 %, **Caro** si está ≥10 % arriba. Pide al menos 10 días con dato."
        )

    # Mayores cambios del día
    st.divider()
    alcance_opt = st.radio(
        "Ver mayores cambios del día en:",
        [mi_plaza, "Todo el país"],
        horizontal=True,
        key="alcance_cambios",
    )
    mercado_filtro = mi_plaza if alcance_opt == mi_plaza else None
    alcance_txt = mi_plaza if mercado_filtro else "todo el país"
    sube, baja = analisis.mayores_cambios(df, fecha_cmp, n=5, mercado=mercado_filtro)

    st.markdown(f"**Mayores cambios · {analisis.fecha_bonita(fecha_cmp, corta=True)}** (variación del DANE frente al día de mercado anterior)")
    col_izq, col_der = st.columns(2)
    if modo == "consumidor":
        bloques = (
            (col_izq, "▼ Bajaron hoy (para aprovechar)", baja),
            (col_der, "▲ Subieron hoy (para reemplazar)", sube),
        )
    else:
        bloques = (
            (col_izq, "▲ Subieron hoy", sube),
            (col_der, "▼ Bajaron hoy", baja),
        )
    for col, titulo, t_df in bloques:
        col.markdown(f"**{titulo}**")
        if t_df.empty:
            col.caption("No hubo variaciones registradas en este grupo para la selección.")
        else:
            col.dataframe(_tabla_cambios_formateada(t_df, factor, etiqueta_unidad), hide_index=True)

    # Resumen para WhatsApp
    with st.expander("📲 Copiar resumen para WhatsApp", expanded=False):
        st.caption("Toca el botón de copiar en la esquina superior derecha del recuadro y pégalo en WhatsApp.")
        st.code(
            analisis.texto_whatsapp(
                fecha=fecha_cmp,
                producto=producto,
                comp=comp,
                sube=sube,
                baja=baja,
                modo=modo,
                mi_plaza=mi_plaza,
                flete_kg=flete_kg,
                factor=factor,
                etiqueta_unidad=etiqueta_unidad,
                sem_mi=sem_mi,
                alcance_cambios=alcance_txt,
            ),
            language=None,
        )

    # Lista tipo tarjetas compactas pensadas para celular
    st.divider()
    st.markdown(f"**Todos los productos · {analisis.fecha_bonita(fecha_cmp, corta=True)}** (vista rápida para celular)")
    res_prod = analisis.resumen_productos_dia(df, fecha_cmp, ref_30d, mi_plaza=mi_plaza)
    if not res_prod.empty:
        f1, f2, f3 = st.columns([1.2, 1.2, 1])
        grupos_disp = ["Todas las categorías"] + sorted(res_prod["grupo"].unique().tolist())
        grupo_sel = f1.selectbox("Categoría", grupos_disp, index=0)
        busqueda = f2.text_input("Buscar producto", placeholder="Ej.: papa, tomate, mango…").strip().lower()
        solo_mi = f3.checkbox(f"Solo con dato en {mi_plaza}", value=False)

        vista = res_prod.copy()
        if grupo_sel != "Todas las categorías":
            vista = vista[vista["grupo"] == grupo_sel]
        if busqueda:
            vista = vista[vista["producto"].str.lower().str.contains(busqueda, na=False)]
        if solo_mi:
            vista = vista[vista["mi_precio"].notna()]

        if vista.empty:
            st.info("No hay productos que coincidan con el filtro.")
        else:
            tarjetas = []
            for _, r in vista.iterrows():
                p_mi = r["mi_precio"]
                precio_txt = analisis.pesos(p_mi, factor) if pd.notna(p_mi) else "Sin dato"
                ref_linea = (
                    f"<div class='sipsa-card-meta'>Ref. en tu plaza: {html.escape(analisis.pesos(p_mi))}/kg</div>"
                    if (pd.notna(p_mi) and factor != 1.0)
                    else ""
                )
                var_txt = (
                    f" · hoy {analisis.pct(r['mi_var_pct'])}"
                    if pd.notna(r["mi_var_pct"])
                    else ""
                )
                sem_lbl = (
                    f"{r['semaforo_etiqueta']} ({analisis.pct(r['semaforo_desv'])})"
                    if r["semaforo_estado"] in ("barato", "normal", "caro")
                    else r["semaforo_etiqueta"]
                )
                badge_html = (
                    f"<span class='sipsa-badge sipsa-badge-{r['semaforo_color']}'>{html.escape(sem_lbl)}</span>"
                )
                tarjetas.append(
                    "<div class='sipsa-prod-card'>"
                    "<div class='sipsa-prod-top'>"
                    f"<div><div class='sipsa-prod-name'>{html.escape(r['producto'])}</div>"
                    f"<div class='sipsa-prod-group'>{html.escape(r['grupo'])}{html.escape(var_txt)}</div></div>"
                    f"<div class='sipsa-prod-price'>{html.escape(precio_txt)}</div>"
                    "</div>"
                    f"{ref_linea}{badge_html}"
                    "<div class='sipsa-prod-rango'>"
                    f"🟢 {html.escape(analisis.pesos(r['min_precio'], factor))} · {html.escape(r['min_mercado'])}<br>"
                    f"🔴 {html.escape(analisis.pesos(r['max_precio'], factor))} · {html.escape(r['max_mercado'])}"
                    "</div></div>"
                )
            st.markdown(f"<div class='sipsa-grid'>{''.join(tarjetas)}</div>", unsafe_allow_html=True)

    with st.expander("📄 Ver tabla comparativa completa y descargar CSV", expanded=False):
        tabla_raw = analisis.tabla_dia(df, fecha_cmp).reset_index()
        tabla_vis = tabla_raw.copy()
        cols_plazas = [c for c in tabla_vis.columns if c not in ("grupo", "producto")]
        tabla_vis = tabla_vis.rename(columns={"grupo": "Categoría", "producto": "Producto"})
        for c in cols_plazas:
            tabla_vis[c] = [analisis.pesos(v, factor) if pd.notna(v) else "—" for v in tabla_vis[c]]
        st.caption(f"Valores mostrados en $/{etiqueta_unidad}. El CSV descargado conserva $/kg en número puro.")
        st.dataframe(tabla_vis, hide_index=True)
        st.download_button(
            "⬇️ Descargar CSV del día ($/kg)",
            tabla_raw.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"sipsa_{fecha_cmp}.csv",
            mime="text/csv",
        )

# ═════════════════════════ EVOLUCIÓN ═════════════════════════════════════════
with tab_evo:
    sel = df[
        (df["producto"] == producto)
        & df["mercado"].isin(mercados_sel)
        & df["fecha"].between(f_ini, f_fin)
        & df["precio"].notna()
    ].copy()
    if not mercados_sel:
        st.info("Elige al menos una plaza en los filtros de la barra lateral.")
    elif sel["fecha"].nunique() < 2:
        st.info("Todavía hay un solo día de datos en este rango. La gráfica aparecerá automáticamente cuando haya dos o más días.")
    else:
        sel["precio_u"] = sel["precio"] * factor
        fig = px.line(
            sel,
            x="fecha",
            y="precio_u",
            color="mercado",
            markers=True,
            color_discrete_sequence=[VERDE, "#1E88E5", "#EF6C00", "#8E24AA", "#546E7A", "#00897B"],
            labels={"fecha": "", "precio_u": f"$/{etiqueta_unidad}", "mercado": "Plaza"},
        )
        marcados = sel[sel["repetido"] | sel["atipico"]]
        if not marcados.empty:
            fig.add_trace(go.Scatter(
                x=marcados["fecha"],
                y=marcados["precio_u"],
                mode="markers",
                name="Dato por revisar",
                marker=dict(symbol="x", size=10, color=ROJO),
                hovertemplate="%{x}<br>$%{y:,.0f}<br>repetido o salto inusual<extra></extra>",
            ))
        fig.update_layout(
            height=430,
            margin=dict(l=0, r=0, t=10, b=0),
            hovermode="x unified",
            separators=",.",
            yaxis=dict(tickprefix="$", tickformat=",.0f"),
            legend=dict(orientation="h", y=1.12, x=0),
        )
        st.plotly_chart(fig)
        st.caption(
            "Las ✕ rojas marcan precios repetidos 3 o más días seguidos o saltos inusuales. "
            "No se borran para que puedas revisarlos antes de sacar conclusiones."
        )
        st.download_button(
            "⬇️ Descargar serie (CSV $/kg)",
            sel.drop(columns=["precio_u"]).to_csv(index=False).encode("utf-8-sig"),
            file_name=f"sipsa_{producto.lower().replace(' ', '_')}.csv",
            mime="text/csv",
        )

# ═════════════════════════ CICLO SEMANAL ═════════════════════════════════════
with tab_ciclo:
    alcance = st.radio("Calcular con", ["Este producto", "Todos los productos"], horizontal=True)
    ciclo, semanas = analisis.ciclo_semanal(
        df, producto if alcance == "Este producto" else None, mercados_sel or None
    )
    if semanas < 3:
        st.info(
            "Esta sección muestra si ciertos días de la semana suelen ser más baratos o más caros. "
            f"Se activa automáticamente cuando haya al menos 3 semanas completas (lunes a viernes) de datos. "
            f"Por ahora hay {semanas} de 3."
        )
    else:
        ciclo["desviacion"] = (ciclo["indice"] - 1) * 100
        fig = go.Figure(go.Bar(
            x=ciclo["dia"],
            y=ciclo["desviacion"],
            marker_color=[VERDE if v >= 0 else ROJO for v in ciclo["desviacion"]],
            text=[f"{v:+.1f}%".replace(".", ",") for v in ciclo["desviacion"]],
            textposition="outside",
        ))
        fig.update_layout(
            height=360,
            margin=dict(l=0, r=0, t=10, b=0),
            separators=",.",
            yaxis=dict(title="% frente al promedio de la semana", ticksuffix="%"),
        )
        st.plotly_chart(fig)
        st.caption(
            f"Cada precio se compara con el promedio de su propia plaza y producto esa semana. "
            f"Basado en {semanas} semanas completas. Es descriptivo: no predice precios futuros."
        )

# ═════════════════════════ SECCIÓN TÉCNICA DISCRETA ══════════════════════════
st.divider()
with st.expander("ℹ️ Información técnica y cobertura de datos", expanded=False):
    st.markdown("**Cobertura por plaza**")
    cob = analisis.cobertura_por_mercado(df).copy()
    if not cob.empty:
        cob_vis = pd.DataFrame({
            "Plaza": cob["mercado"],
            "Días con datos": cob["dias"],
            "Productos por día": [f"{x:.1f}".replace(".", ",") for x in cob["productos_por_dia"]],
            "% precios repetidos": [f"{x:.1f}%".replace(".", ",") for x in cob.get("pct_repetidos", [0] * len(cob))],
            "% saltos atípicos": [f"{x:.1f}%".replace(".", ",") for x in cob.get("pct_atipicos", [0] * len(cob))],
        })
        st.dataframe(cob_vis, hide_index=True)

    st.markdown("**Registro de actualizaciones**")
    cargas = _cargas(V)
    if not cargas.empty:
        cargas_vis = pd.DataFrame({
            "Día": [analisis.fecha_bonita(f, corta=True) for f in cargas["fecha"]],
            "Filas": cargas["filas"],
            "Plazas": cargas["mercados"],
            "Productos": cargas["productos"],
            "Actualizado (hora Colombia)": [_hora_bogota(t) for t in cargas["cargado_en"]],
            "Archivo de origen": cargas["archivo"].fillna("—"),
            "Avisos de revisión": cargas["advertencias"].fillna("—"),
        })
        st.dataframe(cargas_vis, hide_index=True)
