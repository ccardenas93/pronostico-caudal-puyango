"""Genera el tablero como una página HTML autocontenida (tablero/index.html)."""

import json

import numpy as np
import pandas as pd
import xarray as xr

from .comun import (CFG, D_AGG, D_EST, D_GEO, D_HIST, D_MOD, D_TAB, D_VER, D_WRF, DATOS, ESTACIONES, ETIQUETAS,
                    MODELOS, PASOS_DIA, UNIDAD_VAR, VARS_HIDRO, VARS_WRF, ahora_local, estado_ciclo, lista,
                    registro)
from .p02_agregar_cuenca import abrir_wrf

log = registro("tablero")
CODIGO_ESTADO = {"completo": 0, "incompleto": 1, "sin trihorarios": 2, "sin carpeta": 3}
FEATS = VARS_HIDRO + VARS_WRF


def fechas(idx):
    return [pd.Timestamp(t).strftime("%Y-%m-%d") for t in idx]


def inventario():
    inv = pd.read_csv(D_WRF / "inventario_ciclos.csv", dtype={"fecha": str})[["fecha", "prec_3h", "temp_3h", "hr_3h"]]
    tramos = [inv]
    hist = D_HIST / "inventario_extraccion.csv"
    if hist.exists():
        h = pd.read_csv(hist, dtype={"fecha": str})[["fecha", "prec_3h", "temp_3h", "hr_3h"]]
        tramos.insert(0, h[~h.fecha.isin(inv.fecha)])
    out = dict(f=[], e=[], p=[], t=[], h=[])
    hoy = pd.Timestamp(ahora_local().date())
    for k, tr in enumerate(tramos):
        tr = tr.set_index(pd.to_datetime(tr.fecha)).drop(columns="fecha").astype(float).fillna(0).astype(int)
        fin = hoy if k == len(tramos) - 1 else tr.index.max()
        for d in pd.date_range(tr.index.min(), fin, freq="D"):
            out["f"].append(d.strftime("%Y-%m-%d"))
            if d in tr.index:
                r = tr.loc[d]
                out["e"].append(CODIGO_ESTADO[estado_ciclo(r.prec_3h, r.temp_3h, r.hr_3h)])
                out["p"].append(int(r.prec_3h)); out["t"].append(int(r.temp_3h)); out["h"].append(int(r.hr_3h))
            else:
                out["e"].append(3); out["p"].append(0); out["t"].append(0); out["h"].append(0)
    return out


def wrf_recientes(n=5):
    df3 = pd.read_csv(D_AGG / "wrf_cuenca_H0591_3h.csv", parse_dates=["ciclo", "valido_local"])
    completos = df3.groupby("ciclo")[["prec", "temp", "hr"]].count().min(axis=1)
    ciclos = completos[completos == 26].index[-n:]
    series = []
    for c in ciclos:
        g = df3[df3.ciclo == c].sort_values("paso")
        g = g[(g.paso >= 1) & (g.paso <= 24)]
        series.append(dict(ciclo=c.strftime("%Y-%m-%d"), t=[t.strftime("%Y-%m-%d %H:%M") for t in g.valido_local],
                           prec=lista(g.prec, 2), temp=lista(g.temp, 1), hr=lista(g.hr, 0)))
    ds = abrir_wrf()
    m = xr.load_dataarray(D_AGG / "mascara_cuenca_H0591.nc")
    campos = {}
    for c in ciclos:
        a = ds.prec_3h.sel(ciclo=c).values
        dias = [np.nansum(a[PASOS_DIA[d]], axis=0) for d in (1, 2, 3)]
        campos[c.strftime("%Y-%m-%d")] = [[lista(f, 1) for f in dia] for dia in dias]
    contorno = json.loads((D_GEO / "cuenca_h0591_wgs84.json").read_text())
    mapa = dict(lat=lista(ds.lat.values, 4), lon=lista(ds.lon.values, 4), frac=[lista(f, 2) for f in m.values],
                cuenca=contorno, campos=campos,
                est=[dict(cod=k, nombre=e["nombre"], lon=e["lon"], lat=e["lat"], tipo=e["tipo"]) for k, e in ESTACIONES.items()])
    ds.close()
    return series, mapa


def construir():
    ahora = ahora_local()
    ser = pd.read_csv(D_EST / "H0591_series_diarias.csv", index_col=0, parse_dates=True)
    inv = inventario()
    ini_wrf = pd.Timestamp(pd.read_csv(D_WRF / "inventario_ciclos.csv", dtype={"fecha": str}).fecha.min())
    q = ser.loc[ini_wrf - pd.Timedelta(days=45):]
    nh = pd.read_csv(D_EST / "H0591_nivel_horario.csv", index_col=0, parse_dates=True)
    nh["motivo_descarte"] = nh.motivo_descarte.fillna("")
    nh = nh[nh.motivo_descarte != "fuera de rango"]
    niv_rec = nh[nh.index >= nh.index.max() - pd.Timedelta(days=35)]
    series3h, mapa = wrf_recientes()

    D = dict(
        q=dict(f=fechas(q.index), q=lista(q.q, 1), clim=lista(q.clim, 1), h=lista(q.h_auto, 2), n=lista(q.horas_validas, 0)),
        nivel=dict(t=[t.strftime("%Y-%m-%d %H:%M") for t in niv_rec.index],
                   h=lista(niv_rec.h.where(niv_rec.motivo_descarte == ""), 2),
                   d=lista(niv_rec.h.where(niv_rec.motivo_descarte == "sensor clavado"), 2)),
        wrf3h=series3h, mapa=mapa, inv=inv, verif={}, pred={}, shap={}, X={},
    )

    D["pron"] = json.loads((D_MOD / "pronostico_actual.json").read_text())
    pares = pd.read_csv(D_VER / "pares_precipitacion.csv", parse_dates=["fecha"])
    for cod, g in pares.groupby("estacion"):
        D["verif"][cod] = dict(nombre=ESTACIONES[cod]["nombre"],
                               dias={str(d): dict(f=fechas(x.fecha), o=lista(x.obs, 2), w=lista(x.wrf, 2)) for d, x in g.groupby("dia")})
    pred = pd.read_csv(D_MOD / "predicciones_verificacion.csv", parse_dates=["ciclo"])
    for h, g in pred.groupby("h"):
        D["pred"][str(h)] = dict(c=fechas(g.ciclo), o=lista(g.obs, 1), pers=lista(g.pers, 1), clim=lista(g.clim, 1),
                                 ntr=[int(v) for v in g.n_entrenamiento], **{k: lista(g[k], 1) for k in MODELOS})
    sh = pd.read_csv(D_MOD / "shap_verificacion.csv", parse_dates=["ciclo"])
    for (h, mod), g in sh.groupby(["h", "modelo"]):
        D["shap"].setdefault(str(h), {})[mod] = dict(c=fechas(g.ciclo), base=lista(g.base, 1), v=[lista(r, 2) for r in g[FEATS].values])
    T = pd.read_csv(D_MOD / "tabla_modelado.csv", index_col=0, parse_dates=True).dropna(subset=FEATS)
    D["X"] = dict(c=fechas(T.index), v=[lista(r, 2) for r in T[FEATS].values])

    estado = json.loads((DATOS / "estado_ejecucion.json").read_text())
    h0591 = estado.get("estaciones", {}).get("resultado", {}).get("h0591", {})
    ult_completo = [f for f, e in zip(inv["f"], inv["e"]) if e == 0][-1]
    hoy = ahora.strftime("%Y-%m-%d")
    avisos = []
    if ult_completo == hoy:
        avisos.append(dict(nivel="ok", texto=f"Ciclo del WRF de hoy ({hoy}) completo"))
    else:
        avisos.append(dict(nivel="aviso", texto=f"El ciclo del WRF de hoy aún no está completo; el último completo es del {ult_completo}"))
    if h0591:
        retraso = h0591.get("horas_de_retraso", 0)
        avisos.append(dict(nivel="ok" if retraso <= 6 else "aviso",
                           texto=f"Último nivel de H0591: {h0591.get('ultimo_valor'):.2f} m el {h0591.get('ultimo_nivel')} ({retraso:.0f} h de retraso)"))
        if h0591.get("sensor_plano_72h"):
            avisos.append(dict(nivel="serio", texto="El nivel de H0591 no ha variado en las últimas 72 horas con dato; conviene revisar el sensor"))
    for t in h0591.get("tramos_sensor_clavado", []):
        if pd.Timestamp(t["fin"]) >= pd.Timestamp(hoy) - pd.Timedelta(days=45):
            avisos.append(dict(nivel="aviso", texto=f"Nivel de H0591 descartado por sensor clavado del {t['inicio']} al {t['fin']} ({t['horas']} h en {t['nivel_min']:.2f} m); esas horas no entran en el caudal ni en los modelos"))
    p = D["pron"]
    dias = (pd.Timestamp(hoy) - pd.Timestamp(p["ciclo"])).days
    if dias > 1:
        avisos.append(dict(nivel="serio", texto=f"El pronóstico de caudal más reciente es del ciclo {p['ciclo']} ({dias} días atrás). Para emitir uno nuevo hacen falta el ciclo completo del WRF y siete días seguidos con caudal válido hasta el día del ciclo"))
    fallos = [k for k, v in estado.items() if isinstance(v, dict) and v.get("ok") is False]
    if fallos:
        avisos.append(dict(nivel="critico", texto="Etapas con error en la última actualización: " + ", ".join(fallos)))

    D["meta"] = dict(
        generado=ahora.strftime("%Y-%m-%d %H:%M"), hoy=hoy, estacion="H0591 Puyango en Campamento Militar",
        area_km2=mapa["cuenca"]["area_km2"], ult_completo=ult_completo, ini_operativo=ini_wrf.strftime("%Y-%m-%d"),
        avisos=avisos, modelos={k: v[0] for k, v in MODELOS.items()}, principal=CFG.get("MODELOS", "principal"),
        feats=FEATS, etiquetas=ETIQUETAS, unidades=UNIDAD_VAR, vars_wrf=VARS_WRF,
        nivel_max_curva=CFG.getfloat("H0591", "nivel_max_curva"), h0591=h0591,
        nivel_rango=[CFG.getfloat("H0591", "nivel_min"), CFG.getfloat("H0591", "nivel_max")],
        horas_minimas_dia=CFG.getint("H0591", "horas_minimas_dia"),
        min_entrenamiento=CFG.getint("MODELOS", "min_entrenamiento"),
    )
    return D


def ejecutar():
    import plotly
    from plotly.offline import get_plotlyjs
    D = construir()
    plantilla = (D_TAB / "plantilla.html").read_text(encoding="utf-8")
    datos = json.dumps(D, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = plantilla.replace("/*__PLOTLY__*/", get_plotlyjs()).replace("/*__DATOS__*/null", datos)
    salida = D_TAB / "index.html"
    tmp = salida.with_suffix(".tmp")
    tmp.write_text(html, encoding="utf-8")
    tmp.replace(salida)
    (D_TAB / "datos_tablero.json").write_text(datos, encoding="utf-8")
    log.info("tablero escrito en %s (%.1f MB, Plotly.js %s)", salida, salida.stat().st_size / 1e6, plotly.__version__)
    return dict(ruta=str(salida), mb=round(salida.stat().st_size / 1e6, 2), avisos=len(D["meta"]["avisos"]))


if __name__ == "__main__":
    print(ejecutar())
