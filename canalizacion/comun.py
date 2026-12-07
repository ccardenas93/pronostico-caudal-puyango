"""Configuración, rutas, convenciones y métricas compartidas por la canalización."""

import configparser
import json
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
CFG = configparser.ConfigParser()
CFG.read(RAIZ / "config.ini", encoding="utf-8")

DATOS = RAIZ / CFG.get("RUTAS", "datos")
D_WRF = DATOS / "wrf"
D_GEO = DATOS / "geo"
D_EST = DATOS / "estaciones"
D_AGG = DATOS / "agregados"
D_VER = DATOS / "verificacion"
D_MOD = DATOS / "modelos"
D_HIST = DATOS / "historico"
D_TAB = RAIZ / CFG.get("RUTAS", "tablero")
D_LOG = RAIZ / CFG.get("RUTAS", "logs")
for _d in (D_WRF, D_GEO, D_EST, D_AGG, D_VER, D_MOD, D_HIST, D_TAB, D_LOG):
    _d.mkdir(parents=True, exist_ok=True)

BBOX = tuple(float(x) for x in CFG.get("CUENCA", "bbox").split(","))
VARS = {"prec": "p.tif", "temp": "_temperatura.tif", "hr": "_humedad.tif"}
UNIDADES = {"prec": "mm", "temp": "degC", "hr": "%"}
PASOS_3H = 26
HORA_INICIO_3H = -2
PASOS_DIA = {d: list(range(8 * (d - 1) + 1, 8 * d + 1)) for d in (1, 2, 3)}
DESFASE_UTC = timedelta(hours=5)

ESTACIONES = {
    "H0591": dict(lon=-80.08196, lat=-3.88293, nombre="Puyango en Cpto. Militar", tipo="hidro"),
    "M5136": dict(lon=-79.619097, lat=-3.720014, nombre="Colegio 13 de Mayo, Portovelo", tipo="meteo", id=66867),
    "M1246": dict(lon=-80.06093, lat=-3.79264, nombre="Las Lajas", tipo="meteo", id=9),
    "M5137": dict(lon=-79.625381, lat=-3.681169, nombre="Extensión U. de Loja, Zaruma", tipo="meteo", id=63808),
}
NEMONICO_PREC = "017140801h"


VARS_HIDRO = ["q0", "q_m1", "q_m2", "q_m3", "q_media7", "q_delta1", "clim0", "sin_doy", "cos_doy"]
VARS_WRF = ([f"{v}_d{d}" for v in ("prec", "temp", "hr", "pmax") for d in (1, 2, 3)]
            + ["prec_acum_d12", "prec_acum_d123"])
ETIQUETAS = {
    "q0": "Caudal del día del ciclo", "q_m1": "Caudal de hace 1 día", "q_m2": "Caudal de hace 2 días",
    "q_m3": "Caudal de hace 3 días", "q_media7": "Caudal medio de 7 días", "q_delta1": "Variación diaria del caudal",
    "clim0": "Climatología del día", "sin_doy": "Época del año (seno)", "cos_doy": "Época del año (coseno)",
    "prec_d1": "Lluvia WRF día 1", "prec_d2": "Lluvia WRF día 2", "prec_d3": "Lluvia WRF día 3",
    "temp_d1": "Temperatura WRF día 1", "temp_d2": "Temperatura WRF día 2", "temp_d3": "Temperatura WRF día 3",
    "hr_d1": "Humedad WRF día 1", "hr_d2": "Humedad WRF día 2", "hr_d3": "Humedad WRF día 3",
    "pmax_d1": "Intensidad máx. WRF día 1", "pmax_d2": "Intensidad máx. WRF día 2", "pmax_d3": "Intensidad máx. WRF día 3",
    "prec_acum_d12": "Lluvia WRF días 1-2", "prec_acum_d123": "Lluvia WRF días 1-3",
}
UNIDAD_VAR = {**{v: "m³/s" for v in ("q0", "q_m1", "q_m2", "q_m3", "q_media7", "q_delta1", "clim0")},
              "sin_doy": "", "cos_doy": "",
              **{f"prec_d{d}": "mm" for d in (1, 2, 3)}, **{f"temp_d{d}": "°C" for d in (1, 2, 3)},
              **{f"hr_d{d}": "%" for d in (1, 2, 3)}, **{f"pmax_d{d}": "mm/3 h" for d in (1, 2, 3)},
              "prec_acum_d12": "mm", "prec_acum_d123": "mm"}
MODELOS = {
    "rf_q": ("Random forest, solo caudal", "hidro"),
    "gb_q": ("Gradient boosting, solo caudal", "hidro"),
    "rf_wrf": ("Random forest, caudal y WRF", "todo"),
    "gb_wrf": ("Gradient boosting, caudal y WRF", "todo"),
}


def caudal(h):
    return 22.8726 * np.power(np.clip(h + 0.50, 0, None), 2.34927)


def ahora_local():
    return (datetime.now(timezone.utc) - DESFASE_UTC).replace(tzinfo=None)


def registro(nombre):
    log = logging.getLogger(nombre)
    if not log.handlers:
        log.setLevel(logging.INFO)
        fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s", "%Y-%m-%d %H:%M:%S")
        h1 = logging.StreamHandler(sys.stdout); h1.setFormatter(fmt); log.addHandler(h1)
        h2 = logging.FileHandler(D_LOG / f"canalizacion_{ahora_local():%Y_%m}.log", encoding="utf-8")
        h2.setFormatter(fmt); log.addHandler(h2)
        log.propagate = False
    return log


def estado_ciclo(prec, temp, hr):
    n = (int(prec), int(temp), int(hr))
    if all(x == PASOS_3H for x in n):
        return "completo"
    if any(x > 0 for x in n):
        return "incompleto"
    return "sin trihorarios"


def escribir_json(ruta, obj):
    tmp = ruta.with_suffix(ruta.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, default=_json), encoding="utf-8")
    tmp.replace(ruta)


def _json(o):
    if isinstance(o, (np.floating,)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (pd.Timestamp, datetime)):
        return o.strftime("%Y-%m-%d %H:%M") if (o.hour or o.minute) else o.strftime("%Y-%m-%d")
    if isinstance(o, np.ndarray):
        return o.tolist()
    raise TypeError(type(o))


def lista(valores, dec=2):
    a = np.asarray(valores, dtype="float64")
    return [None if not np.isfinite(x) else round(float(x), dec) for x in a]


def nse(o, p):
    return float(1 - ((p - o) ** 2).sum() / ((o - o.mean()) ** 2).sum())


def kge(o, p):
    r = np.corrcoef(o, p)[0, 1]
    a = p.std() / o.std()
    b = p.mean() / o.mean()
    return float(1 - np.sqrt((r - 1) ** 2 + (a - 1) ** 2 + (b - 1) ** 2))


def rmse(o, p):
    return float(np.sqrt(((p - o) ** 2).mean()))


def pbias(o, p):
    return float(100 * (p - o).sum() / o.sum())


def evaluar(o, p):
    j = pd.DataFrame({"o": np.asarray(o, float), "p": np.asarray(p, float)}).dropna()
    if len(j) < 10 or j.o.std() == 0:
        return dict(n=len(j), NSE=np.nan, KGE=np.nan, RMSE=np.nan, PBIAS=np.nan, NSE_alto=np.nan, RMSE_alto=np.nan, n_alto=0)
    alto = j[j.o >= j.o.quantile(0.9)]
    ok_alto = len(alto) > 10 and alto.o.std() > 0
    return dict(n=len(j), NSE=nse(j.o, j.p), KGE=kge(j.o, j.p), RMSE=rmse(j.o, j.p), PBIAS=pbias(j.o, j.p),
                NSE_alto=nse(alto.o, alto.p) if ok_alto else np.nan,
                RMSE_alto=rmse(alto.o, alto.p) if ok_alto else np.nan, n_alto=len(alto))
