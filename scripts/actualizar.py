"""
actualizar.py — descarga los anexos nuevos del SIPSA, los valida y los guarda en SQLite.

Uso:
    python scripts/actualizar.py                          # últimos 5 días hábiles (el modo diario)
    python scripts/actualizar.py --desde 2026-03-01       # carga histórica hasta hoy
    python scripts/actualizar.py --archivo ruta/anex-SIPSADiario-17nov2026.xlsx   # un Excel ya descargado

Códigos de salida: 0 = todo bien (los días sin publicación no cuentan como error);
                   1 = algún día falló la descarga o la validación y NO se guardó.
Los días buenos se guardan aunque otro falle; el fallo queda visible en el código de salida.
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from sipsa import db, fuente  # noqa: E402
from sipsa.parser import ErrorDeFormato, leer_anexo  # noqa: E402

MIN_MERCADOS = 5      # un día con menos plazas que esto se considera defectuoso
MIN_PRODUCTOS = 20
PRECIO_MAX = 200_000  # $/kg; por encima es un error de captura, no un precio
CAIDA_VOLUMEN = 0.5   # alerta si el día trae menos de la mitad de las filas habituales


def fecha_de_nombre(nombre: str) -> date | None:
    m = re.search(r"SIPSADiario-(\d{2})([a-z]{3})(\d{4})", nombre, re.IGNORECASE)
    if not m or m.group(2).lower() not in fuente.MESES:
        return None
    return date(int(m.group(3)), fuente.MESES.index(m.group(2).lower()) + 1, int(m.group(1)))


def procesar(con, contenido, fecha: date | None, archivo: str) -> dict:
    """Valida un anexo y lo guarda. Devuelve {'estado': 'cargado'|'error', 'detalle': str}."""
    try:
        a = leer_anexo(contenido, fecha=fecha)
    except ErrorDeFormato as e:
        return {"estado": "error", "detalle": f"formato: {e}"}

    f = fecha or a.fecha_hoja
    adv = list(a.advertencias)

    if a.fecha_hoja and fecha and a.fecha_hoja != fecha:
        return {"estado": "error",
                "detalle": f"la hoja dice {a.fecha_hoja} pero el archivo es del {fecha}; no se guarda"}
    d = a.datos
    n_merc, n_prod = d["mercado"].nunique(), d["producto"].nunique()
    if n_merc < MIN_MERCADOS or n_prod < MIN_PRODUCTOS:
        return {"estado": "error",
                "detalle": f"muy pocos datos ({n_merc} plazas, {n_prod} productos); no se guarda"}

    malos = (d["precio"] <= 0) | (d["precio"] > PRECIO_MAX)
    if malos.any():
        adv.append(f"{int(malos.sum())} precios fuera de rango (0, {PRECIO_MAX:,}] anulados")
        d = d.copy()
        d.loc[malos, "precio"] = None
        d = d[~(d["precio"].isna() & d["var_pct"].isna())]

    mercados_ok, productos_ok = db.conocidos(con)
    if mercados_ok:
        nuevos_m = sorted(set(d["mercado"]) - mercados_ok)
        nuevos_p = sorted(set(d["producto"]) - productos_ok)
        if nuevos_m:
            adv.append("plazas nuevas (¿renombre?): " + "; ".join(nuevos_m))
        if nuevos_p:
            adv.append("productos nuevos (¿renombre?): " + "; ".join(nuevos_p))
    med = db.mediana_filas_recientes(con, excluir=f.isoformat())
    if med and len(d) < CAIDA_VOLUMEN * med:
        adv.append(f"volumen bajo: {len(d)} filas frente a ~{med:.0f} habituales")

    n = db.guardar_dia(con, f.isoformat(), d, archivo, adv)
    detalle = f"{n} filas, {d['mercado'].nunique()} plazas"
    if adv:
        detalle += " | AVISO: " + " | ".join(adv)
    return {"estado": "cargado", "detalle": detalle}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", default=str(RAIZ / "datos" / "sipsa.db"))
    p.add_argument("--dias", type=int, default=5, help="últimos N días hábiles (por defecto 5)")
    p.add_argument("--desde", help="AAAA-MM-DD: carga todos los días hábiles desde esa fecha")
    p.add_argument("--hasta", help="AAAA-MM-DD (por defecto, hoy en Bogotá)")
    p.add_argument("--archivo", help="cargar un .xlsx local en vez de descargar")
    args = p.parse_args(argv)

    con = db.conectar(args.db)
    resultados = []

    if args.archivo:
        ruta = Path(args.archivo)
        res = procesar(con, ruta, fecha_de_nombre(ruta.name), ruta.name)
        resultados.append((ruta.name, res))
    else:
        hoy = datetime.now(ZoneInfo("America/Bogota")).date()
        hasta = date.fromisoformat(args.hasta) if args.hasta else hoy
        dias = (fuente.rango_habil(date.fromisoformat(args.desde), hasta)
                if args.desde else fuente.dias_habiles_hasta(hasta, args.dias))
        for d in dias:
            try:
                contenido, motivo = fuente.descargar(d)
            except RuntimeError as e:
                resultados.append((d.isoformat(), {"estado": "error", "detalle": str(e)}))
                continue
            if contenido is None:
                resultados.append((d.isoformat(), {"estado": "sin_publicacion", "detalle": motivo}))
                continue
            resultados.append((d.isoformat(), procesar(con, contenido, d, fuente.nombre_anexo(d))))

    for nombre, r in resultados:
        icono = {"cargado": "OK ", "sin_publicacion": "-- ", "error": "ERR"}[r["estado"]]
        print(f"[{icono}] {nombre}: {r['detalle']}")
    cargados = sum(r["estado"] == "cargado" for _, r in resultados)
    errores = sum(r["estado"] == "error" for _, r in resultados)
    print(f"\nResumen: {cargados} cargados, {errores} con error, "
          f"{len(resultados) - cargados - errores} sin publicación.")
    con.close()
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main())
