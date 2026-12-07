"""Ingesta del WRF operativo: del recurso compartido SMB al archivo recortado a la cuenca."""

import configparser
import io
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import rasterio
import xarray as xr
from rasterio.windows import Window, from_bounds

from .comun import (BBOX, CFG, D_WRF, HORA_INICIO_3H, PASOS_3H, UNIDADES, VARS, ahora_local,
                    estado_ciclo, registro)

log = registro("ingesta")
RE_CICLO = re.compile(r"\d{4}-\d{2}-\d{2}")
RE_3H = re.compile(r"(\d{4}-\d{2}-\d{2})_(\d{1,2})h00(?:-(\d{1,2})h00)?")
RUTA_INV = D_WRF / "inventario_ciclos.csv"
RUTA_MALLA = D_WRF / "malla.json"
COLS_INV = ["prec_3h", "temp_3h", "hr_3h", "estado", "actualizado"]
_hilo = threading.local()
SUB = CFG.get("SMB", "subcarpeta")


def conectar():
    from smb.SMBConnection import SMBConnection
    cp = configparser.ConfigParser()
    cp.read(CFG.get("SMB", "config_externo"), encoding="utf-8")
    s = cp["SMB"]
    conn = SMBConnection(s["usuario"], s["password"], s.get("cliente", "srvjupyter"), s["servidor"],
                         domain=s.get("dominio", ""), use_ntlm_v2=True, is_direct_tcp=True)
    if not conn.connect(s["servidor"], 445, timeout=60):
        raise ConnectionError(f"no se pudo conectar al servidor SMB {s['servidor']}")
    return conn, s["compartido"], s["ruta_modelo"].rstrip("/")


def conexion_hilo():
    if not hasattr(_hilo, "c"):
        _hilo.c = conectar()
    return _hilo.c


def listar(conn, share, ruta):
    try:
        return [f for f in conn.listPath(share, ruta) if f.filename not in (".", "..")]
    except Exception:
        return []


def descargar(ruta):
    conn, share, _ = conexion_hilo()
    buf = io.BytesIO()
    conn.retrieveFile(share, ruta, buf)
    return buf.getvalue()


def malla_desde(contenido):
    with rasterio.MemoryFile(contenido) as mem, mem.open() as src:
        win = from_bounds(*BBOX, transform=src.transform).round_offsets().round_lengths()
        tr = src.window_transform(win)
        ny, nx = int(win.height), int(win.width)
        lon = tr.c + tr.a * (np.arange(nx) + 0.5)
        lat = tr.f + tr.e * (np.arange(ny) + 0.5)
        return dict(col_off=int(win.col_off), row_off=int(win.row_off), nx=nx, ny=ny,
                    ancho=src.width, alto=src.height, dx=float(tr.a), dy=float(abs(tr.e)),
                    lat=[round(float(v), 6) for v in lat], lon=[round(float(v), 6) for v in lon])


def obtener_malla(carpetas):
    if RUTA_MALLA.exists():
        return json.loads(RUTA_MALLA.read_text())
    conn, share, raiz = conexion_hilo()
    for c in reversed(carpetas):
        ruta = f"{raiz}/{c}/{SUB}/prec/3horas/tif"
        for f in sorted(listar(conn, share, ruta), key=lambda x: x.filename):
            if f.filename.endswith(VARS["prec"]):
                malla = malla_desde(descargar(f"{ruta}/{f.filename}"))
                RUTA_MALLA.write_text(json.dumps(malla))
                log.info("malla fijada con %s: ventana %dx%d celdas", f.filename, malla["ny"], malla["nx"])
                return malla
    raise FileNotFoundError("ningún ciclo contiene GeoTIFF trihorarios de precipitación")


def paso_de(nombre, fecha):
    m = RE_3H.match(nombre)
    if not m:
        return None
    h_ini, h_fin = int(m.group(2)), m.group(3)
    t = datetime.strptime(m.group(1), "%Y-%m-%d") + timedelta(hours=h_ini)
    if h_fin is not None:
        t += timedelta(hours=(int(h_fin) - h_ini) % 24)
    horas = int((t - fecha).total_seconds() // 3600) - HORA_INICIO_3H
    if horas % 3 or not 0 <= horas // 3 < PASOS_3H:
        return None
    return horas // 3


def procesar_ciclo(nombre, malla):
    conn, share, raiz = conexion_hilo()
    fecha = datetime.strptime(nombre, "%Y-%m-%d")
    win = Window(malla["col_off"], malla["row_off"], malla["nx"], malla["ny"])
    datos, inv = {}, {"fecha": nombre}
    for var, sufijo in VARS.items():
        a3 = np.full((PASOS_3H, malla["ny"], malla["nx"]), np.nan, "float32")
        leidos = set()
        ruta = f"{raiz}/{nombre}/{SUB}/{var}/3horas/tif"
        for f in sorted(listar(conn, share, ruta), key=lambda x: x.filename):
            if f.isDirectory or not f.filename.endswith(sufijo):
                continue
            paso = paso_de(f.filename, fecha)
            if paso is None:
                continue
            try:
                with rasterio.MemoryFile(descargar(f"{ruta}/{f.filename}")) as mem, mem.open() as src:
                    if (src.width, src.height) != (malla["ancho"], malla["alto"]):
                        log.warning("%s: malla distinta (%dx%d), se omite", f.filename, src.width, src.height)
                        continue
                    a3[paso] = src.read(1, window=win).astype("float32")
                    leidos.add(paso)
            except Exception as e:
                log.warning("%s/%s no se pudo leer: %s", nombre, f.filename, str(e)[:120])
        datos[f"{var}_3h"] = a3
        inv[f"{var}_3h"] = len(leidos)
    return fecha, datos, inv


def guardar(resultados, malla):
    por_anio = {}
    for fecha, datos, _ in resultados:
        por_anio.setdefault(fecha.year, []).append((fecha, datos))
    for anio, lote in sorted(por_anio.items()):
        lote.sort(key=lambda x: x[0])
        nuevo = xr.Dataset(coords={
            "ciclo": ("ciclo", np.array([f for f, _ in lote], dtype="datetime64[ns]")),
            "paso": ("paso", np.arange(PASOS_3H)),
            "horas_desde_ciclo": ("paso", HORA_INICIO_3H + 3 * np.arange(PASOS_3H)),
            "lat": ("lat", np.array(malla["lat"])), "lon": ("lon", np.array(malla["lon"]))})
        for var in VARS:
            nuevo[f"{var}_3h"] = (("ciclo", "paso", "lat", "lon"), np.stack([d[f"{var}_3h"] for _, d in lote]))
        ruta = D_WRF / f"wrf_puyango_{anio}.nc"
        if ruta.exists():
            viejo = xr.load_dataset(ruta)
            viejo = viejo.sel(ciclo=~viejo.ciclo.isin(nuevo.ciclo.values))
            ds = xr.concat([viejo, nuevo], dim="ciclo", data_vars="minimal", coords="minimal").sortby("ciclo")
        else:
            ds = nuevo
        for v in ds.variables:
            ds[v].encoding = {}
        ds["ciclo"].attrs = {"descripcion": "día del ciclo de pronóstico (hora local)"}
        ds["paso"].attrs = {"descripcion": "índice del paso trihorario"}
        ds["horas_desde_ciclo"].attrs = {"descripcion": "horas desde las 00h00 locales del día del ciclo (hora final del intervalo)"}
        for var in VARS:
            ds[f"{var}_3h"].attrs = {"units": UNIDADES[var]}
        ds.attrs = dict(fuente="WRF operativo del INAMHI, GeoTIFF trihorarios de MODELO_WRF (SMB)", bbox=str(BBOX),
                        resolucion_grados=malla["dx"], zona_horaria="hora local Ecuador (UTC-5)")
        tmp = ruta.with_suffix(".nc.tmp")
        ds.to_netcdf(tmp, encoding={f"{v}_3h": {"zlib": True, "complevel": 4, "dtype": "float32"} for v in VARS})
        tmp.replace(ruta)
        log.info("escrito %s (%.1f MB, %d ciclos)", ruta.name, ruta.stat().st_size / 1e6, ds.sizes["ciclo"])


def leer_inventario():
    if RUTA_INV.exists():
        return pd.read_csv(RUTA_INV, dtype={"fecha": str}).set_index("fecha")
    return pd.DataFrame(columns=COLS_INV, index=pd.Index([], name="fecha"))


def actualizar_inventario(inv, resultados):
    marca = ahora_local().strftime("%Y-%m-%d %H:%M")
    for _, _, i in resultados:
        inv.loc[i["fecha"], COLS_INV] = [i["prec_3h"], i["temp_3h"], i["hr_3h"],
                                         estado_ciclo(i["prec_3h"], i["temp_3h"], i["hr_3h"]), marca]
    inv = inv.sort_index()
    inv.to_csv(RUTA_INV)
    return inv


def ejecutar():
    t0 = time.time()
    conn, share, raiz = conexion_hilo()
    hoy = ahora_local().date()
    carpetas = sorted(f.filename for f in conn.listPath(share, raiz)
                      if f.isDirectory and RE_CICLO.fullmatch(f.filename) and f.filename <= str(hoy))
    inv = leer_inventario()
    limite = str(hoy - timedelta(days=CFG.getint("SMB", "reintentar_dias")))
    pendientes = [c for c in carpetas
                  if c not in inv.index or (inv.at[c, "estado"] != "completo" and c >= limite)]
    log.info("%d carpetas de ciclo en el recurso (%s a %s); %d por procesar",
             len(carpetas), carpetas[0], carpetas[-1], len(pendientes))
    completos = 0
    if pendientes:
        malla = obtener_malla(carpetas)
        with ThreadPoolExecutor(CFG.getint("SMB", "hilos")) as ex:
            res = list(ex.map(lambda c: procesar_ciclo(c, malla), pendientes))
        guardar(res, malla)
        inv = actualizar_inventario(inv, res)
        completos = int((inv.loc[pendientes, "estado"] == "completo").sum())
    seg = round(time.time() - t0, 1)
    log.info("ingesta terminada: %d ciclos (%d completos) en %.1f s", len(pendientes), completos, seg)
    return dict(carpetas=len(carpetas), procesados=len(pendientes), completos=completos, segundos=seg)


if __name__ == "__main__":
    print(ejecutar())
