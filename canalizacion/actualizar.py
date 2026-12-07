"""Actualización completa: ingesta, agregación, estaciones, verificación, modelos y tablero."""

import argparse
import importlib
import json
import sys
import time
import traceback
import warnings

from .comun import DATOS, ahora_local, escribir_json, registro

warnings.filterwarnings("ignore")
log = registro("actualizar")
ETAPAS = dict(ingesta="p01_ingesta_wrf", agregacion="p02_agregar_cuenca", estaciones="p03_estaciones",
              verificacion="p04_verificacion_wrf", modelos="p05_modelos", tablero="p06_tablero")


def main(etapas):
    ruta = DATOS / "estado_ejecucion.json"
    estado = json.loads(ruta.read_text()) if ruta.exists() else {}
    estado["inicio"] = ahora_local().strftime("%Y-%m-%d %H:%M")
    errores = 0
    for nombre in etapas:
        t0 = time.time()
        log.info("=== %s ===", nombre)
        try:
            res = importlib.import_module(f".{ETAPAS[nombre]}", __package__).ejecutar()
            estado[nombre] = dict(ok=True, resultado=res, segundos=round(time.time() - t0, 1),
                                  fecha=ahora_local().strftime("%Y-%m-%d %H:%M"))
        except Exception as e:
            errores += 1
            log.error("la etapa %s falló: %s\n%s", nombre, e, traceback.format_exc())
            estado[nombre] = dict(ok=False, error=str(e)[:300], segundos=round(time.time() - t0, 1),
                                  fecha=ahora_local().strftime("%Y-%m-%d %H:%M"))
        estado["fin"] = ahora_local().strftime("%Y-%m-%d %H:%M")
        escribir_json(ruta, estado)
    log.info("actualización terminada con %d etapa(s) con error", errores)
    return 1 if errores else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Actualiza datos, modelos y tablero del Puyango")
    ap.add_argument("--solo", nargs="+", choices=ETAPAS)
    codigo = main(ap.parse_args().solo or list(ETAPAS))
    # salida directa: con todas las etapas cargadas el intérprete terminaba con código 139 al cerrarse
    import logging
    import os
    logging.shutdown()
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(codigo)
