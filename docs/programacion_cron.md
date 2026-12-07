# Programación de la actualización diaria

Estado al 30 de noviembre de 2026: **la tarea no está instalada**. Todo lo demás está listo y
probado; falta un paso que solo puede dar el administrador de la plataforma.

## Por qué no se pudo instalar desde el JupyterHub

El tutorial de la plataforma (`Tutoriales/Tuto_CRON.ipynb`) indica programar tareas con
`python-crontab`, que es lo que hace `programar_cron.py`. Ese método llama por debajo al comando
`crontab`, y hoy el comando falla desde cualquier cuaderno:

```
>>> from crontab import CronTab
>>> CronTab(user=True)
OSError: Read crontab jupyter-ccardenas: crontabs/jupyter-ccardenas/: fopen: Permission denied
```

La causa está en la configuración del servicio de cada usuario, no en el código:

| Comprobación | Resultado |
|---|---|
| `systemctl show jupyter-ccardenas.service -p NoNewPrivileges` | `NoNewPrivileges=yes` |
| `ls -l /usr/bin/crontab` | `-rwxr-sr-x root crontab`, es decir, necesita el bit setgid |
| `grep NoNewPrivs /proc/self/status` | `NoNewPrivs: 1` |
| `crontab -l` | `fopen: Permission denied` |

Con `NoNewPrivileges` el sistema ignora el bit setgid, el comando no entra al grupo `crontab` y
no puede leer ni escribir la carpeta de tareas. El método funcionó antes: la salida guardada en
el tutorial es de diciembre de 2025 y en este mismo usuario hubo ocho tareas hasta el 28 de julio
de 2026 (`cron_backups/`). El servidor se reinició el 5 de noviembre de 2026.

No hay alternativa dentro de la sesión: no existe un gestor de systemd para el usuario, no está
`at`, y cualquier proceso que se deje en segundo plano muere cuando el JupyterHub apaga el
servidor por inactividad (`KillMode=control-group`). El servicio `cron` sí está activo, así que
la tarea correrá en cuanto quede instalada.

## Qué pedir al administrador

Que instale esta línea en el crontab del usuario `jupyter-ccardenas` (por ejemplo con
`sudo crontab -u jupyter-ccardenas -e`), o que vuelva a permitir `crontab` desde el JupyterHub:

```
30 6,9 * * * cd /home/jupyter-ccardenas/tfm-puyango && PYTHONUTF8=1 /usr/bin/flock -n /home/jupyter-ccardenas/tfm-puyango/logs/cron.lock /opt/tljh/user/bin/python3 -m canalizacion.actualizar >> /home/jupyter-ccardenas/tfm-puyango/logs/cron.log 2>&1 # tfm-puyango
```

La misma línea sale de `python3 programar_cron.py`. Si se vuelve a permitir `crontab`,
basta con `python3 programar_cron.py --instalar`.

## Qué hace la tarea

- **Horario.** 06h30 y 09h30, hora del servidor. Entre el 10 y el 30 de noviembre de 2026 los
  GeoTIFF del ciclo del día llegaron al recurso compartido entre las 03h22 y las 06h06, casi
  siempre cerca de las 05h00. La corrida de las 06h30 los recoge y la de las 09h30 cubre un ciclo
  que llegue tarde.
- **Carga.** Una corrida tarda alrededor de un minuto y usa como máximo ocho hilos.
- **`PYTHONUTF8=1`.** Cron no define el idioma y los mensajes del registro llevan tildes.
- **`flock -n`.** Si una corrida sigue en marcha, la siguiente no arranca.
- **Registro.** `logs/cron.log`, además de `logs/canalizacion_AAAA_MM.log` y
  `datos/estado_ejecucion.json`.
- **Código de salida.** 0 si todas las etapas terminaron bien y 1 si alguna falló.

## Cómo se probó

`python3 programar_cron.py --probar` ejecuta la orden con el entorno mínimo que da cron (solo
`HOME`, `LOGNAME`, `PATH` y `SHELL`, sin las variables de Jupyter). Las seis etapas terminan sin
error en ese entorno, incluidas las consultas a BANADIH y la lectura del recurso compartido.

La prueba destapó un fallo: con todas las etapas en un mismo proceso, el intérprete terminaba con
una violación de segmento al cerrarse (código 139), después de haber escrito todos los
resultados. Cada etapa por separado terminaba con 0. Se corrigió en `canalizacion/actualizar.py`
saliendo directamente con el código real de la actualización, sin el cierre ordenado del
intérprete.

## Mientras no haya cron

La actualización se lanza a mano con `python3 -m canalizacion.actualizar`. Conviene no dejar pasar meses: el recurso compartido solo
conserva unos diez meses de ciclos y lo que no se haya ingerido se pierde.
