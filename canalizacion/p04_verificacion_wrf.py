"""Verificación de la precipitación del WRF frente a las estaciones automáticas de la cuenca."""

import numpy as np
import pandas as pd

from .comun import D_AGG, D_EST, D_VER, PASOS_DIA, registro

log = registro("verificacion")
UMBRALES = (1, 10, 20)


def metricas(o, p):
    j = pd.DataFrame({"o": o, "p": p}).dropna()
    out = dict(n=len(j))
    if len(j) < 20:
        return out
    out.update(media_obs=j.o.mean(), media_wrf=j.p.mean(),
               razon_medias=j.p.mean() / j.o.mean() if j.o.mean() > 0 else np.nan,
               sesgo_mm=(j.p - j.o).mean(), mae=(j.p - j.o).abs().mean(), corr=j.o.corr(j.p))
    for u in UMBRALES:
        a = ((j.o >= u) & (j.p >= u)).sum(); b = ((j.o < u) & (j.p >= u)).sum(); c = ((j.o >= u) & (j.p < u)).sum()
        out[f"POD_{u}"] = a / (a + c) if a + c else np.nan
        out[f"FAR_{u}"] = b / (a + b) if a + b else np.nan
        out[f"CSI_{u}"] = a / (a + b + c) if a + b + c else np.nan
        out[f"n_obs_{u}"] = int((j.o >= u).sum())
    return out


def ejecutar():
    obs = pd.read_csv(D_EST / "precipitacion_diaria.csv", index_col=0, parse_dates=True)
    px = pd.read_csv(D_AGG / "wrf_pixel_estaciones_3h.csv", parse_dates=["ciclo"])
    pares = []
    for cod in obs.columns:
        d = px[px.estacion == cod]
        for dia, pasos in PASOS_DIA.items():
            g = d[d.paso.isin(pasos)].groupby("ciclo").prec.agg(["sum", "count"])
            w = g["sum"][g["count"] == len(pasos)]
            w.index = w.index + pd.Timedelta(days=dia - 1)
            j = pd.DataFrame({"obs": obs[cod], "wrf": w}).dropna()
            j.insert(0, "dia", dia); j.insert(0, "estacion", cod)
            pares.append(j.rename_axis("fecha").reset_index())
    pares = pd.concat(pares, ignore_index=True)
    pares.to_csv(D_VER / "pares_precipitacion.csv", index=False, float_format="%.2f")

    filas, mens = [], []
    for (cod, dia), j in pares.groupby(["estacion", "dia"]):
        filas.append(dict(estacion=cod, dia=dia, desde=j.fecha.min().date(), hasta=j.fecha.max().date(),
                          **metricas(j.obs, j.wrf)))
        m = j.groupby(j.fecha.dt.month)[["obs", "wrf"]].mean()
        m["n"] = j.groupby(j.fecha.dt.month).obs.count()
        m.insert(0, "dia", dia); m.insert(0, "estacion", cod)
        mens.append(m.rename_axis("mes").reset_index())
    tab = pd.DataFrame(filas)
    tab.to_csv(D_VER / "metricas_precipitacion.csv", index=False, float_format="%.3f")
    pd.concat(mens, ignore_index=True).to_csv(D_VER / "metricas_mensuales.csv", index=False, float_format="%.2f")
    log.info("verificación: %d pares estación-día; estaciones %s", len(pares), ", ".join(sorted(pares.estacion.unique())))
    return dict(pares=int(len(pares)), estaciones=sorted(pares.estacion.unique().tolist()))


if __name__ == "__main__":
    print(ejecutar())
