# 🥬 Precios mayoristas SIPSA (DANE)

Explorador de los precios mayoristas diarios de alimentos frescos en las principales
plazas de Colombia (Corabastos, CMA, Bazurto, Mercasa…), en $/kg.

**Fuente:** DANE · Sistema de Información de Precios y Abastecimiento del Sector Agropecuario (SIPSA),
anexo diario «Componente precios mayoristas». Los datos son del DANE; este repositorio solo los
descarga, valida y presenta. Código propio, escrito desde cero.

## Qué hace la app

| Pestaña | Para qué |
|---|---|
| 📍 Comparar plazas | Dónde está más barato/caro un producto un día dado, mayores subidas y bajas, tabla completa y CSV |
| 📈 Evolución | Serie de precios por plaza; las ✕ rojas marcan datos dudosos |
| 📅 Ciclo semanal | Si ciertos días de la semana tienden a ser más caros (requiere ≥ 3 semanas completas) |
| 🔎 Calidad de datos | Cobertura por plaza y registro de cada carga con sus avisos |

No hay pronósticos a propósito: con pocas semanas de historia un pronóstico no mejora
al simple «mañana = hoy», y sería una promesa que los datos no sostienen.

## Estructura

```
app.py                     interfaz Streamlit
sipsa/fuente.py            URL del anexo por fecha y descarga
sipsa/parser.py            lee el Excel (estructura detectada por contenido, no por celdas fijas)
sipsa/limpieza.py          nombres canónicos de plazas, productos y grupos
sipsa/db.py                SQLite; la carga de un día es idempotente
sipsa/calidad.py           marcas de calidad (precios repetidos, atípicos); marcan, no borran
sipsa/analisis.py          comparaciones y ciclo semanal
scripts/actualizar.py      pipeline (descarga → valida → guarda)
tests/                     pruebas, con el anexo real del 18-nov-2026 como ejemplo
datos/sipsa.db             base de datos
.github/workflows/         actualización automática (lunes a viernes, 5 p. m. Bogotá)
```

## ⚠️ Primer paso: cargar historia

La base incluida trae **un solo día** (18-nov-2026, el anexo con el que se verificó el lector).
Antes de publicar, carga más:

```bash
pip install -r requirements-pipeline.txt
python scripts/actualizar.py --desde 2026-03-01      # ajusta la fecha inicial
python tests/test_sipsa.py                           # opcional: correr las pruebas
```

Cada día hábil es una descarga de ~350 KB. Los días sin publicación (festivos) se reportan como
`--` y no son error. Los días cuyo Excel no pase la validación se rechazan y salen como `ERR`,
sin guardar nada de ese día. **Revisa esa lista:** el lector se verificó con el formato de
noviembre de 2026; anexos de meses anteriores pueden traer variaciones.

También puedes cargar un Excel que ya descargaste:
`python scripts/actualizar.py --archivo ~/Descargas/anex-SIPSADiario-17nov2026.xlsx`

## Probar en local

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Publicar en Streamlit Community Cloud

1. Sube **todo el contenido** de esta carpeta a un repositorio nuevo de GitHub (incluida `datos/sipsa.db`).
   Verifica en GitHub que `datos/sipsa.db` aparezca con su tamaño real.
2. En <https://share.streamlit.io> → **Create app** → tu repo → **Main file path:** `app.py`.

## Actualización automática

`.github/workflows/actualizar.yml` corre de lunes a viernes a las 5:00 p. m. (Bogotá), vuelve a
procesar los **últimos 5 días hábiles** (así una ejecución perdida se recupera sola) y hace commit
de la BD si cambió; Streamlit Cloud se redespliega solo. También se puede lanzar a mano desde
**Actions → Actualizar precios SIPSA → Run workflow**, con una fecha inicial para cargas históricas.

Si el push falla con 403: **Settings → Actions → General → Workflow permissions → Read and write**.

## Cómo se protege la calidad de los datos

- El día se rechaza (y no se guarda) si la fecha dentro del Excel no coincide con la del archivo,
  si trae menos de 5 plazas o 20 productos, o si no tiene la estructura esperada.
- Precios ≤ 0 o > $200.000/kg se anulan y quedan anotados en los avisos de esa carga.
- Se avisa de plazas o productos nuevos (posibles renombres) y de caídas bruscas de volumen.
- Precios repetidos 3+ días y saltos atípicos se **marcan**, no se borran.
- Si algún día falla, los demás igual se guardan, pero la ejecución sale en rojo.

## Limitaciones

- Solo productos frescos (verduras, frutas, tubérculos y plátanos); el SIPSA diario no incluye
  proteínas, granos procesados ni lácteos.
- La variación «Var %» es la que publica el DANE frente al día de mercado anterior de cada plaza.
- Las plazas que reportan cambian según el día de la semana.
