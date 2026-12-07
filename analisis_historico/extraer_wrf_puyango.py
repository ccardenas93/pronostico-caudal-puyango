"""Extrae la ventana de la cuenca del Puyango del archivo WRF (GeoTIFF) y la."""
import argparse
import csv
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import rasterio
import xarray as xr
from rasterio.windows import from_bounds

RAIZ = Path("/Volumes/T7 Shield/Tesis_Puyango/archivo_wrf/Ecuador2")
BBOX = (-80.35, -4.15, -79.35, -3.45)
VARS = {"prec": "p", "temp": "temperatura", "hr": "humedad"}
UNIDADES = {"prec": "mm", "temp": "degC", "hr": "%"}
PASOS_3H = 26
HORA_INICIO_3H = -2

RE_3H = re.compile(r"(\d{4}-\d{2}-\d{2})_(\d{1,2})h00(?:-(\d{1,2})h00)?")


def ventana_y_coords(ruta_tif):
    with rasterio.open(ruta_tif) as src:
        win = from_bounds(*BBOX, transform=src.transform).round_offsets().round_lengths()
        tr = src.window_transform(win)
        ny, nx = int(win.height), int(win.width)
        lon = tr.c + tr.a * (np.arange(nx) + 0.5)
        lat = tr.f + tr.e * (np.arange(ny) + 0.5)
    return win, lat, lon


def leer(ruta, win):
    with rasterio.open(ruta) as src:
        return src.read(1, window=win).astype("float32")


def procesar_dia(args):
    carpeta, win, ny, nx = args
    fecha = datetime.strptime(carpeta.name, "%Y-%m-%d")
    datos = {}
    inv = {"fecha": carpeta.name}
    for var, sufijo in VARS.items():
        a3 = np.full((PASOS_3H, ny, nx), np.nan, "float32")
        n3 = 0
        for f in sorted((carpeta / var / "3horas").glob("*.tif")):
            m = RE_3H.match(f.name)
            if not m:
                continue
            h_ini, h_fin = int(m.group(2)), m.group(3)
            t = datetime.strptime(m.group(1), "%Y-%m-%d") + timedelta(hours=h_ini)
            if h_fin is not None:
                h_fin = int(h_fin)
                t += timedelta(hours=(h_fin - h_ini) % 24)
            paso = int((t - fecha).total_seconds() // 3600) - HORA_INICIO_3H
            if paso % 3 or not 0 <= paso // 3 < PASOS_3H:
                continue
            try:
                a3[paso // 3] = leer(f, win)
                n3 += 1
            except rasterio.errors.RasterioIOError:
                pass
        datos[f"{var}_3h"] = a3
        inv[f"{var}_3h"] = n3
    return fecha, datos, inv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raiz", type=Path, default=RAIZ)
    ap.add_argument("--salida", type=Path, required=True)
    ap.add_argument("--desde", default="1900-01-01")
    ap.add_argument("--hasta", default="2100-01-01")
    ap.add_argument("--procesos", type=int, default=4)
    a = ap.parse_args()
    a.salida.mkdir(parents=True, exist_ok=True)

    carpetas = sorted(p for p in a.raiz.iterdir()
                      if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.name) and a.desde <= p.name <= a.hasta)
    if not carpetas:
        sys.exit("no hay carpetas de fecha en el rango")
    primer_tif = next((f for c in carpetas for f in sorted(c.rglob("*.tif"))
                       if "clipped" not in f.parts), None)
    if primer_tif is None:
        sys.exit("ninguna carpeta del rango contiene GeoTIFF")
    win, lat, lon = ventana_y_coords(primer_tif)
    ny, nx = len(lat), len(lon)
    print(f"{len(carpetas)} días; ventana {ny}x{nx} píxeles; lat {lat.min():.3f}..{lat.max():.3f} lon {lon.min():.3f}..{lon.max():.3f}")

    tareas = [(c, win, ny, nx) for c in carpetas]
    resultados = []
    with ProcessPoolExecutor(a.procesos) as ex:
        for i, r in enumerate(ex.map(procesar_dia, tareas, chunksize=8), 1):
            resultados.append(r)
            if i % 100 == 0:
                print(f"  {i}/{len(carpetas)}", flush=True)

    with open(a.salida / "inventario_extraccion.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(resultados[0][2].keys()))
        w.writeheader()
        w.writerows(r[2] for r in resultados)

    por_anio = {}
    for fecha, datos, _ in resultados:
        por_anio.setdefault(fecha.year, []).append((fecha, datos))
    for anio, lista in sorted(por_anio.items()):
        fechas = np.array([f for f, _ in lista], dtype="datetime64[ns]")
        ds = xr.Dataset(coords={
            "ciclo": ("ciclo", fechas, {"descripcion": "día del ciclo de pronóstico (hora local)"}),
            "paso": ("paso", np.arange(PASOS_3H), {"descripcion": "índice del paso trihorario"}),
            "horas_desde_ciclo": ("paso", HORA_INICIO_3H + 3 * np.arange(PASOS_3H),
                                   {"descripcion": "horas desde las 00h00 locales del día del ciclo"}),
            "lat": ("lat", lat), "lon": ("lon", lon)})
        for var in VARS:
            ds[f"{var}_3h"] = (("ciclo", "paso", "lat", "lon"),
                               np.stack([d[f"{var}_3h"] for _, d in lista]), {"units": UNIDADES[var]})
        ds.attrs.update(fuente="WRF INAMHI, GeoTIFF trihorarios exportados con GrADS (Ecuador2); los acumulados diarios se derivan de estos pasos",
                        bbox=str(BBOX), resolucion_grados=0.027, zona_horaria="hora local Ecuador (UTC-5)")
        comp = {v: {"zlib": True, "complevel": 4} for v in ds.data_vars}
        ruta = a.salida / f"wrf_puyango_{anio}.nc"
        ds.to_netcdf(ruta, encoding=comp)
        print(f"escrito {ruta} ({ruta.stat().st_size/1e6:.1f} MB, {len(lista)} ciclos)")


if __name__ == "__main__":
    main()
