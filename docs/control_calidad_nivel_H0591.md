# Control de calidad del nivel de H0591: sensor clavado y límite del rango

Registro de las dos decisiones tomadas el 30 de noviembre de 2026 por Carlos Cárdenas: descartar
el tramo en que el sensor estuvo clavado (apartados 1 a 6) y subir el límite superior del rango
físico de 7 a 10 m (apartado 7). Describe qué pasó, qué regla se aplicó, cómo se comprobó, qué
cambió en los resultados y qué queda abierto.

## 1. Qué pasó

El sensor automático de nivel de H0591 (BANADIH, estación 61974, nemónico 014100401h) repitió la
misma lectura durante casi cuatro semanas. Horas en hora local.

| Momento | Lectura |
|---|---|
| 29 de octubre, antes de las 16h00 | 13 horas con dato, entre 0,74 y 2,04 m, con una caída brusca |
| 29 de octubre 16h00 a 26 de noviembre 10h00 | 652 lecturas, todas de 1,46 m salvo tres de 1,47 m (dos el 1 de noviembre y una el 16) |
| 26 de noviembre 11h00 | 702,80 m, valor espurio del reinicio |
| 26 de noviembre 12h00 en adelante | El nivel vuelve a variar: 1,89 m a las 12h00, 3,29 m a las 23h00 |
| 27 de noviembre 02h00 | Máximo de 5,77 m, por encima del rango de la curva de descarga (5,20 m) |

La crecida del 27 de noviembre es coherente con la lluvia observada en M5136 Portovelo, 38,7 mm el
26 y 27,7 mm el 27 (días de 22h00 a 22h00, `datos/estaciones/precipitacion_diaria.csv`), de modo que el dato posterior al reinicio se considera válido.

Convertida con la curva de descarga, la lectura de 1,46 m da un caudal constante de 111,15 m³/s.
Ese valor no es una observación y, mientras estuvo en la serie, entró en los predictores, en el
entrenamiento y en la verificación de los modelos.

## 2. Regla añadida

En `canalizacion/p03_estaciones.py`, función `sensor_clavado`, aplicada al nivel horario después
del filtro de rango físico y antes de promediar por día.

> Se descartan las horas de todo tramo de 120 horas o más en el que el nivel varía 0,01 m o menos.

- Una ventana de 120 horas se considera quieta si la diferencia entre su máximo y su mínimo es de
  0,01 m o menos y tiene al menos el 70 % de las horas con dato.
- Se descartan todas las horas cubiertas por alguna ventana quieta. Un tramo más corto que 120
  horas nunca se descarta; uno más largo se descarta entero.
- Parámetros en `config.ini`, sección `[H0591]`: `horas_clavado = 120` y
  `tolerancia_clavado = 0.01`.
- Un día sigue entrando en la serie de caudal si conserva 12 horas válidas o más
  (`horas_minimas_dia`), como antes.

La tolerancia de un centímetro existe porque el sensor clavado no repitió siempre el mismo
número: tres de las 652 lecturas fueron de 1,47 m.

## 3. Comprobación

**Sensibilidad a los umbrales.** Sobre las 20.949 horas en rango de la serie (6 de noviembre de
2023 a 30 de noviembre de 2026):

| Horas | Tolerancia (m) | Tramos marcados | Horas marcadas | Tramo |
|---|---|---|---|---|
| 120 | 0,01 | 1 | 652 | 29 oct 16h00 a 26 nov 10h00 |
| 48 | 0,01 | 1 | 652 | el mismo |
| 72 | 0,01 | 1 | 652 | el mismo |
| 240 | 0,01 | 1 | 652 | el mismo |
| 120 | 0,02 | 1 | 652 | el mismo |
| 120 | 0,00 | 2 | 572 | 1 nov 23h00 a 26 nov 10h00, partido el 16 nov a las 23h00 |

Con cualquier combinación razonable la regla marca solo este episodio y ningún estiaje real en
tres años de datos. Con tolerancia cero la marca empieza tarde, tras las lecturas de 1,47 m del 1 de
noviembre, y se parte en dos tramos (352 y 220 horas) por la lectura de 1,47 m del 16, lo que
confirma que hace falta el centímetro de tolerancia.

**Pruebas automáticas.** `tests/test_basico.py`, clase `SensorClavado`, cuatro pruebas: marca el
tramo largo completo y solo ese, tolera huecos dentro del tramo, no marca una serie que varía y
el registro agrupa las horas en un único tramo. Las 12 pruebas pasan en el portátil y en el
servidor.

## 4. Efecto

| | Antes | Después |
|---|---|---|
| Horas de nivel descartadas por rango (límite de 7 m) | 11 | 11 |
| Horas descartadas por sensor clavado | 0 | 652 |
| Días con caudal automático | 3.004 | 2.976 |
| Ciclos verificados a un día | 549 | 524 |
| Último ciclo verificado | 28 de noviembre | 20 de septiembre |

Los 28 días que pierden el caudal van del 29 de octubre al 25 de noviembre. El 26 de noviembre se
conserva con exactamente 12 horas válidas, las de 12h00 a 23h00; su media (2,12 m) es la de la
tarde, ya en la rama ascendente de la crecida.

NSE de la verificación de origen móvil, calculado con los mismos pronósticos guardados antes y
después del descarte:

| Período | Horizonte | Persistencia antes | Persistencia después | RF caudal y WRF antes | RF caudal y WRF después |
|---|---|---|---|---|---|
| Operativo, desde 2025-09 | 1 día | 0,75 | 0,95 | 0,87 | 0,94 |
| | 2 días | 0,64 | 0,91 | 0,73 | 0,87 |
| | 3 días | 0,69 | 0,87 | 0,68 | 0,80 |
| Todo, desde 2023-01 | 1 día | 0,73 | 0,79 | 0,78 | 0,80 |
| | 2 días | 0,54 | 0,60 | 0,66 | 0,69 |
| | 3 días | 0,44 | 0,46 | 0,58 | 0,61 |
| 2023-01 a 2024-03 | 1, 2 y 3 días | 0,73, 0,49 y 0,33 | sin cambio | 0,75, 0,62 y 0,54 | sin cambio |

Con los días clavados dentro, los modelos con WRF parecían superar a la persistencia en el período
operativo (0,87 frente a 0,75 a un día). Era un artefacto: la serie pasaba de 111 m³/s constantes
a la crecida del 27 de noviembre, y la persistencia fallaba ese salto mientras los modelos lo
amortiguaban. Sin esos días, la persistencia vuelve a ser la mejor configuración en el período
operativo, que es el resultado que ya se tenía el 11 de noviembre.

## 5. Consecuencia operativa

El predictor «caudal medio de siete días» exige siete días seguidos con caudal válido. Tras el
descarte, el último ciclo con todos los predictores es el del 21 de septiembre, porque octubre
tuvo pocos días válidos antes de que el sensor se clavara. El pronóstico vuelve con el ciclo del
2 de diciembre, cuando se completan siete días válidos desde el 26 de noviembre, siempre que el
sensor siga transmitiendo. El tablero lo avisa.

## 6. Dónde queda registrado

| Qué | Dónde |
|---|---|
| Motivo de descarte de cada hora | `datos/estaciones/H0591_nivel_horario.csv`, columna `motivo_descarte` |
| Un renglón por tramo descartado | `datos/estaciones/H0591_control_calidad.csv` |
| Serie y pronósticos de antes del descarte | `datos/modelos/antes_control_calidad_2026-11-30/` (servidor) |
| Corrida con el descarte | `logs/corrida_control_calidad.log` (servidor) |
| Regla, parámetros y efecto para el usuario | Tablero, vista «Acerca de», apartado «Control de calidad del nivel» |
| Horas descartadas a la vista | Tablero, gráfico «Nivel del río en las últimas cinco semanas», trazo gris |
| Aviso del tramo reciente | Tablero, franja de avisos, durante 45 días |
| Descripción de la regla | `README.md`, apartado «Control de calidad del nivel» |

Los parámetros del control de calidad forman parte de la firma de la verificación
(`datos/modelos/cache_verificacion.json`): si cambian, todos los meses se recalculan. En esta
ocasión la firma se actualizó sin recalcular los meses cerrados, porque la regla solo marca un
tramo que empieza el 29 de octubre y no altera ningún dato anterior. Lo confirma que las métricas
de 2023-01 a 2024-03 no cambian.

## 7. Límite superior del rango físico: de 7 a 10 m

El filtro de rango, anterior a la regla del sensor clavado, descartaba todo nivel por encima de
7 m. Con ese límite se perdían seis horas de abril de 2025 que son la cresta de dos crecidas
reales. Lo muestra la forma del hidrograma, que sube y baja de manera continua (con asterisco,
las horas que se descartaban):

| Crecida | Niveles horarios (m) |
|---|---|
| 10 de abril 18h00 a 11 de abril 05h00 | 5,33 · 6,35 · 6,79 · 7,24* · 6,87 · 7,00 · 7,31* · 7,40* · 7,23* · 6,78 · 6,21 · 5,74 |
| 22 de abril 20h00 a 23 de abril 02h00 | 4,28 · 5,61 · 7,14* · 7,28* · 6,40 · 5,68 · 5,04 |

Las lecturas espurias del sensor son de otro orden: 50,00, 217,03, 258,31, 541,07 y 702,80 m, cada
una en una hora aislada. No hay ninguna lectura entre 7,40 y 50 m, de modo que cualquier límite
entre ambos valores produce la misma serie. Se fijó `nivel_max = 10.0` en `config.ini`.

| | Límite de 7 m | Límite de 10 m |
|---|---|---|
| Horas descartadas por rango | 11 | 5 |
| Horas válidas por encima del rango de la curva (5,20 m) | 62 | 68 |
| Caudal medio del 10 de abril de 2025 (m³/s) | 1.171,9 | 1.231,6 |
| Caudal medio del 11 de abril de 2025 (m³/s) | 1.289,9 | 1.448,3 |
| Caudal medio del 22 de abril de 2025 (m³/s) | 914,9 | 1.026,7 |

Solo cambian esos tres días. Ninguno está en la tabla de modelado, porque el archivo del WRF no
tiene ciclos entre marzo de 2024 y septiembre de 2025; se comprobó que la tabla es idéntica antes
y después (1.523 ciclos, 26 columnas), así que los modelos y sus métricas no cambian y la firma de
la verificación se actualizó sin recalcular. El cambio sí afecta al hidrograma y a cualquier uso
posterior de la serie de 2025.

Esas horas están por encima del rango de validez de la curva de descarga (5,20 m), de modo que su
caudal es una extrapolación. Antes también lo eran las 62 horas entre 5,20 y 7 m; el cambio no
introduce un problema nuevo, pero los caudales de crecida de la serie siguen dependiendo de esa
extrapolación.

Copia de la serie y de la tabla con el límite de 7 m en
`datos/modelos/antes_control_calidad_2026-11-30/` del servidor (`*_limite_7m.csv`). Corrida con
el límite nuevo en `logs/corrida_limite_10m.log`.

## 8. Qué queda abierto

- **Extrapolación de la curva.** 68 horas válidas superan los 5,20 m del rango de la curva de
  descarga, con un máximo de 7,40 m. Sus caudales no están respaldados por aforos.
- **Media del 26 de noviembre.** Entra con 12 horas, todas de la tarde. Si se prefiere, se
  descarta el día subiendo `horas_minimas_dia` o marcándolo a mano.
- **Nivel anterior a noviembre de 2023.** Llega ya promediado por día desde el archivo histórico,
  así que la regla no lo revisa.
- **Siete días seguidos.** La definición estricta del caudal medio de siete días deja al sistema
  sin pronóstico una semana después de cada corte. Relajarla cambiaría un predictor del trabajo.
- **Cero del sensor.** Sigue sin resolverse si el nivel de 2025 y 2026 está unos 0,4 m por encima
  del de 2024 por un cambio de cero.
