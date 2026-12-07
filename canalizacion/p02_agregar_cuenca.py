"""Máscara de la cuenca de H0591 sobre la malla del WRF y agregación por cuenca."""

import glob
import json

import numpy as np
import pandas as pd
import xarray as xr

from .comun import CFG, D_AGG, D_GEO, D_WRF, ESTACIONES, PASOS_DIA, RAIZ, registro

log = registro("agregacion")
RUTA_MASCARA = D_AGG / "mascara_cuenca_H0591.nc"
RUTA_CONTORNO = D_GEO / "cuenca_h0591_wgs84.json"


def abrir_wrf():
    return xr.open_mfdataset(sorted(glob.glob(str(D_WRF / "wrf_puyango_*.nc"))), combine="by_coords")


def poligono_cuenca():
    import pyogrio
    import shapely
    from rasterio.warp import transform_geom
    from shapely.geometry import mapping, shape
    meta, _, geoms, _ = pyogrio.raw.read(str(RAIZ / CFG.get("CUENCA", "poligono")))
    g = shapely.union_all(shapely.from_wkb(geoms))
    return shape(transform_geom(meta["crs"], "EPSG:4326", mapping(g))), g.area / 1e6


def mascara(lat, lon):
    if RUTA_MASCARA.exists():
        return xr.load_dataarray(RUTA_MASCARA)
    from shapely.geometry import box
    cuenca, area_km2 = poligono_cuenca()
    dx = float(abs(np.diff(lon).mean())); dy = float(abs(np.diff(lat).mean()))
    frac = np.zeros((len(lat), len(lon)))
    for i, y in enumerate(lat):
        for j, x in enumerate(lon):
            celda = box(x - dx / 2, y - dy / 2, x + dx / 2, y + dy / 2)
            frac[i, j] = celda.intersection(cuenca).area / celda.area
    m = xr.DataArray(frac, coords={"lat": lat, "lon": lon}, dims=("lat", "lon"), name="fraccion",
                     attrs={"descripcion": "fracción de la celda WRF dentro de la cuenca de H0591", "area_km2": round(area_km2, 1)})
    m.to_netcdf(RUTA_MASCARA)
    area_celda = dx * 111.32 * np.cos(np.deg2rad(lat.mean())) * dy * 110.57
    log.info("máscara: %d celdas tocadas, %d completas, suma %.1f celdas ≈ %.0f km² (polígono %.0f km²)",
             int((frac > 0).sum()), int((frac > 0.99).sum()), frac.sum(), frac.sum() * area_celda, area_km2)
    geom = cuenca if cuenca.geom_type == "Polygon" else max(cuenca.geoms, key=lambda p: p.area)
    xs, ys = geom.exterior.xy
    RUTA_CONTORNO.write_text(json.dumps(dict(area_km2=round(area_km2, 1), lon=[round(v, 4) for v in xs],
                                             lat=[round(v, 4) for v in ys])))
    return m


def diario_desde_3h(df):
    filas = []
    for d, pasos in PASOS_DIA.items():
        g = df[df.paso.isin(pasos)].groupby("ciclo")
        s = g.agg(prec=("prec", "sum"), pmax=("prec", "max"), temp=("temp", "mean"), hr=("hr", "mean"),
                  n_p=("prec", "count"), n_t=("temp", "count"), n_h=("hr", "count"))
        s = s[(s.n_p == len(pasos)) & (s.n_t == len(pasos)) & (s.n_h == len(pasos))].drop(columns=["n_p", "n_t", "n_h"])
        s = s.reset_index(); s.insert(1, "dia", d); filas.append(s)
    return pd.concat(filas).sort_values(["ciclo", "dia"])


def ejecutar():
    ds = abrir_wrf()
    lat, lon = ds.lat.values, ds.lon.values
    m = mascara(lat, lon)
    w = m / m.sum()
    horas = dict(zip(ds.paso.values.tolist(), ds.horas_desde_ciclo.values.tolist()))

    def agg(da):
        return (da * w).sum(["lat", "lon"], skipna=False).where(da.notnull().any(["lat", "lon"]))

    res3 = xr.Dataset({v: agg(ds[f"{v}_3h"]) for v in ("prec", "temp", "hr")}).compute()
    df3 = res3.to_dataframe().reset_index()
    df3["horas_desde_ciclo"] = df3.paso.map(horas)
    df3["valido_local"] = pd.to_datetime(df3.ciclo) + pd.to_timedelta(df3.horas_desde_ciclo, unit="h")
    df3 = df3[["ciclo", "paso", "horas_desde_ciclo", "valido_local", "prec", "temp", "hr"]].sort_values(["ciclo", "paso"])
    df3.to_csv(D_AGG / "wrf_cuenca_H0591_3h.csv", index=False, float_format="%.4f")
    dfd = diario_desde_3h(df3)
    dfd.to_csv(D_AGG / "wrf_cuenca_H0591_diario.csv", index=False, float_format="%.4f")

    filas = []
    for cod, e in ESTACIONES.items():
        j = int(np.abs(lon - e["lon"]).argmin()); i = int(np.abs(lat - e["lat"]).argmin())
        sub = ds.isel(lat=i, lon=j)
        d = xr.Dataset({v: sub[f"{v}_3h"] for v in ("prec", "temp", "hr")}).compute().to_dataframe().reset_index()
        d = d[["ciclo", "paso", "prec", "temp", "hr"]]
        d.insert(0, "estacion", cod)
        d["valido_local"] = pd.to_datetime(d.ciclo) + pd.to_timedelta(d.paso.map(horas), unit="h")
        filas.append(d)
    pd.concat(filas).to_csv(D_AGG / "wrf_pixel_estaciones_3h.csv", index=False, float_format="%.4f")
    ds.close()
    n_dias = int(dfd.groupby("ciclo").dia.count().eq(3).sum())
    log.info("agregados: %d ciclos, %d con los tres días de pronóstico completos", df3.ciclo.nunique(), n_dias)
    return dict(ciclos=int(df3.ciclo.nunique()), ciclos_tres_dias=n_dias)


if __name__ == "__main__":
    print(ejecutar())
