# ── mejoras de limpieza, colisiones y análisis ciudadano ──────────────────────
def test_limpieza_quita_invisibles():
    assert limpieza.limpiar_texto("To\u200bmate\ufeff\xad") == "Tomate"
    assert limpieza.canon_producto("Tomate\u200b *") == ("Tomate", True)


def test_resolver_colisiones():
    from sipsa.parser import _resolver_colisiones

    adv = []
    regs_dif = [
        {"fecha": "2026-11-18", "mercado": "Sincelejo, Nuevo Mercado", "ciudad": "Sincelejo",
         "grupo": "Verduras y hortalizas", "producto": "Tomate", "variedad_predominante": 0,
         "precio": 5000.0, "var_pct": 0.32, "_fila": 10, "_raw": "Tomate"},
        {"fecha": "2026-11-18", "mercado": "Sincelejo, Nuevo Mercado", "ciudad": "Sincelejo",
         "grupo": "Verduras y hortalizas", "producto": "Tomate", "variedad_predominante": 0,
         "precio": 4375.0, "var_pct": 0.30, "_fila": 11, "_raw": "Tomate\u200b"},
    ]
    out = _resolver_colisiones(regs_dif, adv)
    assert len(out) == 2
    assert len({r["producto"] for r in out}) == 2
    assert any("Colisión" in a for a in adv)

    adv2 = []
    regs_dup = [regs_dif[0], {**regs_dif[0], "_fila": 12, "_raw": "Tomate  "}]
    out2 = _resolver_colisiones(regs_dup, adv2)
    assert len(out2) == 1
    assert any("duplicado" in a for a in adv2)


def test_analisis_formatos_y_semaforo():
    assert analisis.pesos(1033) == "$1.033"
    assert analisis.pesos(5000, 0.5) == "$2.500"
    assert analisis.pesos(None) == "—"
    assert analisis.pesos(-500) == "-$500"
    assert analisis.pct(0.12) == "+12%"
    assert analisis.pct(0.12, signo=False) == "12%"
    assert analisis.factor_unidad("Libra (500 g)")[0] == 0.5
    assert analisis.factor_unidad("Bulto", 25) == (25.0, "bulto (25 kg)")
    assert analisis.clasificar_semaforo(3000, 3000, 5)["estado"] == "sin_historia"
    assert analisis.clasificar_semaforo(2600, 3000, 12)["estado"] == "barato"
    assert analisis.clasificar_semaforo(3050, 3000, 12)["estado"] == "normal"
    assert analisis.clasificar_semaforo(3400, 3000, 12)["estado"] == "caro"
    assert analisis.clasificar_semaforo(None, 3000, 12)["estado"] == "sin_dato"


def test_analisis_productor_flete_y_titular():
    d = pd.DataFrame([
        {"fecha": "2026-11-18", "mercado": "Bogotá, Corabastos", "grupo": "Tubérculos, raíces y plátanos",
         "producto": "Papa negra", "precio": 2500.0, "var_pct": 0.0},
        {"fecha": "2026-11-18", "mercado": "Montería, Mercado del Sur", "grupo": "Tubérculos, raíces y plátanos",
         "producto": "Papa negra", "precio": 3200.0, "var_pct": 0.05},
    ])
    cp = analisis.comparar_plazas_vista(
        d, "Papa negra", "2026-11-18", modo="productor", mi_plaza="Bogotá, Corabastos", flete_kg=400
    )
    assert cp.iloc[0]["mercado"] == "Montería, Mercado del Sur"
    assert cp.iloc[0]["precio_neto"] == 2800.0
    assert cp.iloc[1]["precio_neto"] == 2500.0

    cp2 = analisis.comparar_plazas_vista(
        d, "Papa negra", "2026-11-18", modo="productor", mi_plaza="Bogotá, Corabastos", flete_kg=900
    )
    assert cp2.iloc[0]["mercado"] == "Bogotá, Corabastos"
    assert "Bogotá, Corabastos" in analisis.resumen_titular(
        cp2, "Papa negra", "2026-11-18", modo="productor", mi_plaza="Bogotá, Corabastos", flete_kg=900
    )

    solo = analisis.comparar_plazas_vista(d.iloc[:1], "Papa negra", "2026-11-18")
    assert "solo" in analisis.resumen_titular(solo, "Papa negra", "2026-11-18").lower()


def test_analisis_cambios_y_un_dia():
    d = pd.DataFrame([
        {"fecha": "2026-11-18", "mercado": "A", "grupo": "Verduras y hortalizas",
         "producto": "Zanahoria", "precio": 2000.0, "var_pct": 0.25},
        {"fecha": "2026-11-18", "mercado": "B", "grupo": "Verduras y hortalizas",
         "producto": "Tomate", "precio": 3000.0, "var_pct": 0.0},
        {"fecha": "2026-11-18", "mercado": "A", "grupo": "Verduras y hortalizas",
         "producto": "Cebolla", "precio": 1500.0, "var_pct": -0.15},
    ])
    sube, baja = analisis.mayores_cambios(d, "2026-11-18")
    assert (sube["var_pct"] > 0).all() and len(sube) == 1
    assert (baja["var_pct"] < 0).all() and len(baja) == 1

    ref = analisis.referencia_30d(d, "2026-11-18")
    assert ref.empty
    res = analisis.resumen_productos_dia(d, "2026-11-18", ref, mi_plaza="A")
    assert (res["semaforo_estado"] == "sin_historia").loc[res["mi_precio"].notna()].all()

    comp = analisis.comparar_plazas_vista(d, "Zanahoria", "2026-11-18")
    wa = analisis.texto_whatsapp("2026-11-18", "Zanahoria", comp, sube, baja, mi_plaza="A")
    assert "Precios SIPSA" in wa and "mayoristas" in wa
