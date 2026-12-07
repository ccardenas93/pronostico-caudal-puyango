"""Máscara de la cuenca de H0591 sobre la malla WRF y agregación por cuenca."""
from pathlib import Path
import glob
import sys
import numpy as np
import pandas as pd
import xarray as xr
import pyogrio, shapely
from shapely.geometry import shape, mapping, box
from rasterio.warp import transform_geom
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE = Path("/Volumes/T7 Shield/Tesis_Puyango/tfm_datos_base")
OUT = Path("/Volumes/T7 Shield/Tesis_Puyango/tfm_analisis/agregados"); OUT.mkdir(parents=True, exist_ok=True)
ESTACIONES = {
    "H0591": (-80.082, -3.883), "H0589": (-79.9325, -3.827778),
    "M5136": (-79.619175, -3.720098), "M0754": (-79.64761, -3.88651),
}

def dibujar_mapa(cuenca, area_km2, lat, lon, dx, dy, frac):
    import matplotlib.patheffects as pe
    from matplotlib.lines import Line2D
    halo = [pe.withStroke(linewidth=3, foreground="white")]
    fig, ax = plt.subplots(figsize=(6.4, 5.0))
    lat_b = np.append(lat + dy / 2, lat[-1] - dy / 2) if lat[0] > lat[-1] else np.append(lat - dy / 2, lat[-1] + dy / 2)
    pc = ax.pcolormesh(np.append(lon - dx / 2, lon[-1] + dx / 2), lat_b, frac,
                       cmap="Blues", vmin=0, vmax=1, edgecolors="#cccccc", linewidth=0.2)
    geom = cuenca if cuenca.geom_type == "Polygon" else max(cuenca.geoms, key=lambda p: p.area)
    xs, ys = geom.exterior.xy
    ax.plot(xs, ys, color="#1f4e79", lw=1.3)
    desplaz = {"H0591": (-8, -14), "H0589": (6, 6), "M5136": (6, 6), "M0754": (6, -14)}
    for cod, (x, y) in ESTACIONES.items():
        hidro = cod.startswith("H")
        ax.plot(x, y, marker="^" if hidro else "o", color="#c55a11" if hidro else "#38761d",
                mec="white", mew=0.8, ms=8, ls="none", zorder=5)
        ox, oy = desplaz[cod]
        ax.annotate(cod, (x, y), textcoords="offset points", xytext=(ox, oy), fontsize=9,
                    fontweight="bold", ha="right" if ox < 0 else "left", color="#222222",
                    path_effects=halo, zorder=6)
    ax.set_xlabel("Longitud"); ax.set_ylabel("Latitud"); ax.set_aspect("equal")
    cb = fig.colorbar(pc, ax=ax, shrink=0.8); cb.set_label("Fracción de la celda dentro de la cuenca")
    leyenda = [Line2D([], [], color="#1f4e79", lw=1.3, label=f"Cuenca de H0591 ({area_km2:.0f} km²)"),
               Line2D([], [], marker="^", color="#c55a11", mec="white", ms=8, ls="none", label="Estación hidrológica"),
               Line2D([], [], marker="o", color="#38761d", mec="white", ms=8, ls="none", label="Estación meteorológica")]
    ax.legend(handles=leyenda, loc="lower left", fontsize=8, framealpha=0.9, edgecolor="none")
    fig.tight_layout(); fig.savefig(OUT / "fig_cuenca_malla_wrf.png", dpi=200); plt.close(fig)

if "--solo-mapa" in sys.argv:
    meta, _, geoms, _ = pyogrio.raw.read(str(BASE / "geo/CUENCA_H0591.shp"))
    g_utm = shapely.union_all(shapely.from_wkb(geoms))
    cuenca = shape(transform_geom(meta["crs"], "EPSG:4326", mapping(g_utm)))
    m = xr.open_dataarray(OUT / "mascara_cuenca_H0591.nc")
    lat, lon = m.lat.values, m.lon.values
    dibujar_mapa(cuenca, g_utm.area / 1e6, lat, lon, float(abs(np.diff(lon).mean())), float(abs(np.diff(lat).mean())), m.values)
    print("mapa ->", OUT / "fig_cuenca_malla_wrf.png"); sys.exit(0)

meta, _, geoms, _ = pyogrio.raw.read(str(BASE / "geo/CUENCA_H0591.shp"))
g_utm = shapely.union_all(shapely.from_wkb(geoms))
area_km2 = g_utm.area / 1e6
cuenca = shape(transform_geom(meta["crs"], "EPSG:4326", mapping(g_utm)))
print(f"Cuenca H0591: {area_km2:.0f} km2, bounds {np.round(cuenca.bounds, 3)}")

ds = xr.open_mfdataset(sorted(glob.glob(str(BASE / "wrf_puyango/wrf_puyango_*.nc"))), combine="by_coords")
lat, lon = ds.lat.values, ds.lon.values
dx = float(abs(np.diff(lon).mean())); dy = float(abs(np.diff(lat).mean()))
frac = np.zeros((len(lat), len(lon)))
for i, y in enumerate(lat):
    for j, x in enumerate(lon):
        cell = box(x - dx / 2, y - dy / 2, x + dx / 2, y + dy / 2)
        frac[i, j] = cell.intersection(cuenca).area / cell.area
mask = xr.DataArray(frac, coords={"lat": lat, "lon": lon}, dims=("lat", "lon"), name="fraccion",
                    attrs={"descripcion": "fracción de la celda WRF dentro de la cuenca de H0591", "area_km2": round(area_km2, 1)})
mask.to_netcdf(OUT / "mascara_cuenca_H0591.nc")
n_cel = int((frac > 0).sum()); n_full = int((frac > 0.99).sum())
area_celda_km2 = dx * 111.32 * np.cos(np.deg2rad(lat.mean())) * dy * 110.57
print(f"celdas con fracción > 0: {n_cel}; completas: {n_full}; suma de fracciones: {frac.sum():.1f} celdas ≈ {frac.sum()*area_celda_km2:.0f} km2 (celda ≈ {area_celda_km2:.1f} km2)")
print("cuenca fuera de la ventana (fracción del área):", round(1 - frac.sum() * area_celda_km2 / area_km2, 3))

w = mask / mask.sum()
def agg(da):
    return (da * w).sum(["lat", "lon"], skipna=False).where(da.notnull().any(["lat", "lon"]))
res3 = xr.Dataset({v: agg(ds[f"{v}_3h"]) for v in ("prec", "temp", "hr")}).compute()
df3 = res3.to_dataframe().reset_index()
df3["horas_desde_ciclo"] = df3["paso"].map(dict(zip(range(26), ds.horas_desde_ciclo.values)))
df3["valido_local"] = pd.to_datetime(df3.ciclo) + pd.to_timedelta(df3.horas_desde_ciclo, unit="h")
df3 = df3[["ciclo", "paso", "horas_desde_ciclo", "valido_local", "prec", "temp", "hr"]]
df3.to_csv(OUT / "wrf_cuenca_H0591_3h.csv", index=False)
PASOS_DIA = {d: list(range(8 * (d - 1) + 1, 8 * d + 1)) for d in (1, 2, 3)}
def diario_desde_3h(df):
    filas = []
    for d, pasos in PASOS_DIA.items():
        g = df[df.paso.isin(pasos)].groupby("ciclo")
        s = g.agg(prec=("prec", "sum"), pmax=("prec", "max"), temp=("temp", "mean"), hr=("hr", "mean"), n_pasos=("prec", "count"))
        s = s[s.n_pasos == len(pasos)].drop(columns="n_pasos").reset_index(); s.insert(1, "dia", d); filas.append(s)
    return pd.concat(filas).sort_values(["ciclo", "dia"])
dfd = diario_desde_3h(df3)
dfd.to_csv(OUT / "wrf_cuenca_H0591_diario.csv", index=False)
print("3h:", df3.shape, "| diario:", dfd.shape)
print("precipitación media de cuenca por paso (mm/3h), promedio de todos los ciclos:")
print(df3.groupby("paso").prec.mean().round(2).to_string())

filas = []
for cod, (x, y) in ESTACIONES.items():
    j = int(np.abs(lon - x).argmin()); i = int(np.abs(lat - y).argmin())
    sub = ds.isel(lat=i, lon=j)
    d = xr.Dataset({v: sub[f"{v}_3h"] for v in ("prec", "temp", "hr")}).compute().to_dataframe().reset_index()
    d.insert(0, "estacion", cod); d["lon_pixel"] = lon[j]; d["lat_pixel"] = lat[i]
    d["horas_desde_ciclo"] = d["paso"].map(dict(zip(range(26), ds.horas_desde_ciclo.values)))
    d["valido_local"] = pd.to_datetime(d.ciclo) + pd.to_timedelta(d.horas_desde_ciclo, unit="h")
    filas.append(d)
pd.concat(filas).to_csv(OUT / "wrf_pixel_estaciones_3h.csv", index=False)

dibujar_mapa(cuenca, area_km2, lat, lon, dx, dy, frac)
print("listo ->", OUT)
