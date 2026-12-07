"""Programa (o retira) la actualización diaria en el cron del usuario."""
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
MARCA = "tfm-puyango"
HORARIO = "30 6,9 * * *"
PYTHON = "/opt/tljh/user/bin/python3"
ORDEN = (f"cd {RAIZ} && PYTHONUTF8=1 /usr/bin/flock -n {RAIZ}/logs/cron.lock "
         f"{PYTHON} -m canalizacion.actualizar >> {RAIZ}/logs/cron.log 2>&1")
LINEA = f"{HORARIO} {ORDEN} # {MARCA}"


def probar():
    import getpass
    import os
    (RAIZ / "logs").mkdir(exist_ok=True)
    entorno = {"HOME": os.path.expanduser("~"), "LOGNAME": getpass.getuser(), "PATH": "/usr/bin:/bin", "SHELL": "/bin/sh"}
    return subprocess.run(["/bin/sh", "-c", ORDEN], env=entorno).returncode


if __name__ == "__main__":
    if "--probar" in sys.argv:
        sys.exit(probar())
    if "--instalar" in sys.argv:
        from crontab import CronTab
        cron = CronTab(user=True)
        cron.remove_all(comment=MARCA)
        cron.new(command=ORDEN, comment=MARCA).setall(HORARIO)
        cron.write()
    else:
        print(LINEA)
