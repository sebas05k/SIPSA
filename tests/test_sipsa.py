"""
Pruebas del pipeline. Con pytest:  pytest -q
Sin pytest:                        python tests/test_sipsa.py
"""

import sys
import tempfile
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from scripts.actualizar import fecha_de_nombre, procesar  # noqa: E402
from sipsa import analisis, db, fuente, limpieza  # noqa: E402
from sipsa.calidad import marcar_calidad  # noqa: E402
from sipsa.parser import ErrorDeFormato, fecha_desde_texto, leer_anexo  # noqa: E402

ANEXO = RAIZ / "tests" / "fixtures" / "anex-SIPSADiario-18nov2026.xlsx"


# ── fuente ────────────────────────────────────────────────────────────────────
def test_url_del_anexo():
    # formatos verificados en la página del DANE
    assert fuente.nombre_anexo(date(2026, 2, 27)) == "anex-SIPSADiario-27feb2026.xlsx"
    assert fuente.nombre_anexo(date(2026, 2, 9)) == "anex-SIPSADiario-09feb2026.xlsx"
    assert fuente.url_anexo(date(2026, 11, 18)).endswith("/SIPSA/anex-SIPSADiario-18nov2026.xlsx")


def test_dias_habiles_saltan_fin_de_semana():
    assert fuente.dias_habiles_hasta(date(2026, 11, 21), 5) == [  # sábado
        date(2026, 11, d) for d in (16, 17, 18, 19, 20)
    ]
    assert fuente.rango_habil(date(2026, 11, 20), date(2026, 11, 24)) == [
        date(2026, 11, 20), date(2026, 11, 23), date(2026, 11, 24)
    ]


def test_fecha_de_nombre_y_de_texto():
    assert fecha_de_nombre("anex-SIPSADiario-18nov2026.xlsx") == date(2026, 11, 18)
    assert fecha_desde_texto("Miércoles 18 de noviembre de 2026") == date(2026, 11, 18)
    assert fecha_desde_texto("texto sin fecha") is None


# ── limpieza ──────────────────────────────────────────────────────────────────
def test_nombres_canonicos():
    assert limpieza.canon_mercado("Medellín,\nCMA") == ("Medellín, CMA", "Medellín")
    assert limpieza.canon_mercado("Pasto, \nEl Potrerillo") == ("Pasto, El Potrerillo", "Pasto")
    assert limpieza.canon_mercado("Popayán") == ("Popayán", "Popayán")
    assert limpieza.canon_mercado("Pereira, La 41")[0] == "Pereira, La 41-Impala"  # alias conocido
    assert limpieza.canon_producto("Aguacate *") == ("Aguacate", True)
    assert limpieza.canon_producto("Papa  criolla") == ("Papa criolla", False)
    assert limpieza.canon_producto("Mango Tommy") == limpieza.canon_producto("Mango tommy")
    assert limpieza.canon_grupo("Tubérculos, raíces y plátanos")[0] == "Tubérculos, raíces y plátanos"
    assert limpieza.canon_grupo("VERDURAS Y HORTALIZAS")[0] == "Verduras y hortalizas"
    assert limpieza.canon_grupo("Lácteos")[1] is False


# ── parser con el anexo real del 18-nov-2026 ──────────────────────────────────
def test_parser_anexo_real():
    a = leer_anexo(ANEXO, fecha=date(2026, 11, 18))
    d = a.datos
    assert a.fecha_hoja == date(2026, 11, 18)
    assert a.advertencias == []
    assert len(a.mercados) == 12 and "Bogotá, Corabastos" in a.mercados
    assert d["producto"].nunique() == 36
    assert set(d["grupo"]) == {"Verduras y hortalizas", "Frutas frescas", "Tubérculos, raíces y plátanos"}
    assert len(d) == 307  # conteo hecho aparte, celda por celda, sobre el Excel
    # las notas al pie no se confunden con productos ni con grupos
    assert not d["producto"].str.startswith("*").any()
    assert not d["producto"].str.contains("no disponible|Variaci", case=False).any()
    # valores conocidos
    fila = d[(d["mercado"] == "Bogotá, Corabastos") & (d["producto"] == "Ahuyama")].iloc[0]
    assert fila["precio"] == 4650 and fila["var_pct"] == 0.02 and fila["grupo"] == "Verduras y hortalizas"
    # «n.d.» en todo el par -> no hay fila
    assert d[(d["mercado"] == "Barranquilla") & (d["producto"] == "Ahuyama")].empty
    # precio con var «n.d.» -> se conserva el precio
    m = d[(d["mercado"] == "Pereira, Mercasa") & (d["producto"] == "Mora de castilla")].iloc[0]
    assert m["precio"] == 8667 and pd.isna(m["var_pct"])
    # asterisco -> columna aparte
    assert d[d["producto"] == "Aguacate"]["variedad_predominante"].eq(1).all()
    assert d["fecha"].eq("2026-11-18").all()


def test_parser_rechaza_archivos_que_no_son_el_anexo():
    for basura in (b"<html>no encontrado</html>", b"PK\x03\x04roto"):
        try:
            leer_anexo(basura, fecha=date(2026, 11, 18))
        except ErrorDeFormato:
            continue
        raise AssertionError("debió lanzar ErrorDeFormato")


# ── base de datos y validaciones del pipeline ─────────────────────────────────
def test_carga_idempotente_y_validaciones():
    with tempfile.TemporaryDirectory() as t:
        con = db.conectar(Path(t) / "x.db")
        for _ in range(3):  # cargar el mismo día varias veces no duplica
            r = procesar(con, ANEXO, date(2026, 11, 18), ANEXO.name)
            assert r["estado"] == "cargado"
        assert con.execute("SELECT COUNT(*) FROM precios").fetchone()[0] == 307
        assert con.execute("SELECT COUNT(*) FROM cargas").fetchone()[0] == 1
        # la hoja dice 18-nov: si el archivo se declara de otro día, se rechaza y no se guarda
        r = procesar(con, ANEXO, date(2026, 11, 17), "anex-SIPSADiario-17nov2026.xlsx")
        assert r["estado"] == "error" and "no se guarda" in r["detalle"]
        assert con.execute("SELECT COUNT(*) FROM cargas").fetchone()[0] == 1
        con.close()


# ── calidad ───────────────────────────────────────────────────────────────────
def _serie(precios, mercado="M", producto="P"):
    fechas = pd.bdate_range("2026-03-02", periods=len(precios)).strftime("%Y-%m-%d")
    return pd.DataFrame({"fecha": fechas, "mercado": mercado, "producto": producto, "precio": precios})


def test_repetidos_desde_el_tercer_dia():
    d = marcar_calidad(_serie([100, 110, 120, 120, 120, 120, 130]))
    assert d["repetido"].tolist() == [False, False, False, False, True, True, False]


def test_atipicos_con_piso_de_relevancia():
    rng = np.random.default_rng(1)
    base = 1000 * np.cumprod(1 + rng.normal(0, 0.02, 30))
    con_salto = base.copy()
    con_salto[15] *= 1.7  # +70 %
    d = marcar_calidad(_serie(con_salto))
    assert d.loc[d.index[15], "atipico"]
    assert d["atipico"].sum() <= 2  # el salto y, a lo sumo, su regreso
    # serie casi plana con un salto de 1 %: no debe marcarse (piso del 15 %)
    plana = np.full(30, 1000.0)
    plana[15] = 1010
    assert not marcar_calidad(_serie(plana))["atipico"].any()
    # pocas observaciones: no se marca nada
    assert not marcar_calidad(_serie([100, 100, 500, 100]))["atipico"].any()


# ── análisis ──────────────────────────────────────────────────────────────────
def test_ciclo_semanal_detecta_lunes_caro():
    efecto = {0: 1.06, 1: 1.03, 2: 1.0, 3: 0.95, 4: 0.96}
    filas = []
    for f in pd.bdate_range("2026-03-02", periods=15):  # 3 semanas completas
        filas.append({"fecha": f.strftime("%Y-%m-%d"), "mercado": "M", "producto": "P",
                      "precio": 1000 * efecto[f.weekday()]})
    t, semanas = analisis.ciclo_semanal(pd.DataFrame(filas))
    assert semanas == 3
    idx = t.set_index("dia")["indice"]
    assert idx["Lunes"] > idx["Miércoles"] > idx["Jueves"]
    # semanas incompletas no cuentan
    t2, s2 = analisis.ciclo_semanal(pd.DataFrame(filas[:4]))
    assert s2 == 0 and t2.empty


def test_comparar_y_cambios_con_el_anexo_real():
    d = leer_anexo(ANEXO, fecha=date(2026, 11, 18)).datos
    c = analisis.comparar_plazas(d, "Papa negra", "2026-11-18")
    assert c["precio"].is_monotonic_increasing and len(c) == 10  # Pasto y Santa Marta traen n.d.
    sube, baja = analisis.mayores_cambios(d, "2026-11-18", n=3)
    assert sube["var_pct"].iloc[0] == 0.47 and baja["var_pct"].iloc[0] <= -0.28


if __name__ == "__main__":
    pruebas = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    fallos = 0
    for nombre, f in pruebas:
        try:
            f()
            print(f"  ok   {nombre}")
        except Exception as e:  # noqa: BLE001
            fallos += 1
            print(f"  FALLA {nombre}: {type(e).__name__}: {e}")
    print(f"\n{len(pruebas) - fallos}/{len(pruebas)} pruebas pasan")
    sys.exit(1 if fallos else 0)
