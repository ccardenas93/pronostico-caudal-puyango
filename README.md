# Pronóstico de caudal del río Puyango (H0591)

Código del Trabajo Fin de Máster de Carlos Cárdenas (UNIR, Máster en Análisis y Visualización de
Datos Masivos). Recorta las salidas del WRF operativo del INAMHI a la cuenca del río Puyango,
las agrega por cuenca, pronostica el caudal medio diario a uno, dos y tres días y genera un
tablero.

## Estructura

```
config.ini                     parámetros; sin credenciales
canalizacion/
    comun.py                   rutas, convenciones y métricas
    p01_ingesta_wrf.py         recurso SMB → NetCDF anual de la cuenca e inventario
    p02_agregar_cuenca.py      máscara de la cuenca y agregados trihorarios y diarios
    p03_estaciones.py          nivel y lluvia de BANADIH, control de calidad y caudal diario
    p04_verificacion_wrf.py    lluvia del WRF frente a las estaciones
    p05_modelos.py             tabla de modelado, verificación, pronóstico y SHAP
    p06_tablero.py             genera tablero/index.html
    actualizar.py              ejecuta las seis etapas
tablero/plantilla.html         plantilla del tablero
tests/                         pruebas de convenciones, métricas y control de calidad
programar_cron.py              tarea diaria
analisis_historico/            análisis del archivo WRF de 2019 a 2024
docs/                          control de calidad del nivel y programación de la tarea
```

## Uso

```bash
pip install -r requirements.txt
pip install --no-deps --target vendor shap slicer
python3 -m unittest discover -s tests
python3 -m canalizacion.actualizar
python3 -m canalizacion.actualizar --solo tablero
```

La primera corrida lee todas las carpetas de ciclo; las siguientes, solo los ciclos nuevos y los
incompletos de los últimos cinco días. Cada etapa escribe en `logs/` y en
`datos/estado_ejecucion.json`, y si una falla las demás continúan. El tablero queda en
`tablero/index.html`, una sola página con los datos y Plotly.js incrustados.

`programar_cron.py` imprime la línea de crontab (06h30 y 09h30), `--probar` la ejecuta en
un entorno como el de cron e `--instalar` la instala.

## Datos

- WRF: recurso compartido SMB del INAMHI. La conexión se lee del archivo indicado en
  `[SMB] config_externo`.
- Estaciones: Banco Nacional de Información Hidrometeorológica, con la librería `banadih` del
  JupyterHub del INAMHI.
- Cuenca: `datos/geo/CUENCA_H0591.shp` (UTM 17S).
- Archivo histórico, opcional: si `datos/historico/` contiene `tabla_modelado_ciclo_horizonte.csv`,
  `H0591_series_diarias_1965_2026.csv` e `inventario_extraccion.csv`, la canalización los integra.

Los datos pertenecen al INAMHI y no están en el repositorio.

## Convenciones

- Hora local del Ecuador continental (UTC−5).
- Un ciclo es la carpeta `AAAA-MM-DD`, con 26 pasos trihorarios que llevan la hora final del
  intervalo. El día de pronóstico *d* suma los pasos 8(d−1)+1 a 8d, de 22h00 a 22h00.
- Caudal: nivel automático promediado por día, con 12 horas válidas o más, y convertido con la
  curva del informe de campo de 2024.
- Control de calidad del nivel: se descartan los valores fuera de 0 a 10 m y los tramos de 120
  horas o más en los que el nivel varía 0,01 m o menos.
- Verificación de origen móvil: cada mes se pronostica con modelos entrenados solo con ciclos cuyo
  caudal objetivo ya se había observado. Los meses cerrados hace más de 45 días se reutilizan;
  para recalcularlos se borra `datos/modelos/cache_verificacion.json`.

## Análisis del archivo histórico

Cinco programas que se ejecutan por separado y en este orden: `extraer_wrf_puyango.py`,
`01_eda_datos_base.py`, `02_agregar_wrf_cuenca.py`, `03_verificar_wrf_estaciones.py` y
`04_lineas_base_y_modelo_preliminar.py`. Las rutas de entrada y salida están al inicio de cada
uno.
