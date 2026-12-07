"""Tabla de modelado, verificación de los modelos, pronóstico del día y explicación SHAP."""

import json
import sys
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor

from .comun import (CFG, D_AGG, D_EST, D_HIST, D_MOD, MODELOS, RAIZ, VARS_HIDRO, VARS_WRF, ahora_local,
                    escribir_json, evaluar, registro)

log = registro("modelos")
SEMILLA = CFG.getint("MODELOS", "semilla")
NUCLEOS = CFG.getint("MODELOS", "nucleos")
MIN_TR = CFG.getint("MODELOS", "min_entrenamiento")
INICIO_VER = CFG.get("MODELOS", "inicio_verificacion")
DIAS_CIERRE = CFG.getint("MODELOS", "dias_cierre")
FEATS = VARS_HIDRO + VARS_WRF
COLS = {"hidro": VARS_HIDRO, "todo": FEATS}
RUTA_FIRMA = D_MOD / "cache_verificacion.json"
sys.path.insert(0, str(RAIZ / "vendor"))
import shap


def crear(clave):
    if clave.startswith("rf"):
        return RandomForestRegressor(n_estimators=500, min_samples_leaf=3, max_features=0.5,
                                     random_state=SEMILLA, n_jobs=NUCLEOS)
    return HistGradientBoostingRegressor(max_iter=400, learning_rate=0.04, max_leaf_nodes=15,
                                         min_samples_leaf=10, l2_regularization=1.0, random_state=SEMILLA)


def explicar(mdl, X):
    ex = shap.TreeExplainer(mdl)
    return float(np.ravel(ex.expected_value)[0]), np.asarray(ex.shap_values(X, check_additivity=False))


def tabla_modelado():
    qs = pd.read_csv(D_EST / "H0591_series_diarias.csv", index_col=0, parse_dates=True).q
    doy = pd.read_csv(D_EST / "H0591_clim_doy.csv", index_col=0).clim
    wd = pd.read_csv(D_AGG / "wrf_cuenca_H0591_diario.csv", parse_dates=["ciclo"])
    W = wd.pivot(index="ciclo", columns="dia", values=["prec", "temp", "hr", "pmax"])
    W.columns = [f"{v}_d{d}" for v, d in W.columns]
    W = W.dropna()
    W["prec_acum_d12"] = W.prec_d1 + W.prec_d2
    W["prec_acum_d123"] = W.prec_d1 + W.prec_d2 + W.prec_d3
    X = pd.DataFrame(index=W.index)
    X["q0"] = qs.reindex(W.index)
    for k in (1, 2, 3):
        X[f"q_m{k}"] = qs.shift(k).reindex(W.index)
    X["q_media7"] = qs.rolling(7).mean().reindex(W.index)
    X["q_delta1"] = X.q0 - X.q_m1
    X["clim0"] = doy.reindex(W.index.dayofyear).values
    X["sin_doy"] = np.sin(2 * np.pi * W.index.dayofyear / 365.25)
    X["cos_doy"] = np.cos(2 * np.pi * W.index.dayofyear / 365.25)
    X = X.join(W[VARS_WRF])
    for h in (1, 2, 3):
        X[f"q_h{h}"] = qs.shift(-h).reindex(W.index)
    origen = "archivo operativo"
    hist = D_HIST / "tabla_modelado_ciclo_horizonte.csv"
    if hist.exists():
        Hh = pd.read_csv(hist, index_col=0, parse_dates=True)
        Hh = Hh[[c for c in X.columns if c in Hh.columns]]
        X = pd.concat([Hh[~Hh.index.isin(X.index)], X]).sort_index()
        origen = "archivo histórico y archivo operativo"
    X.index.name = "ciclo"
    return X, doy, origen


def clim_en(doy, fechas):
    return doy.reindex(pd.DatetimeIndex(fechas).dayofyear).values


def firma():
    hist = D_HIST / "tabla_modelado_ciclo_horizonte.csv"
    return dict(version=1, historico=[hist.stat().st_size, int(hist.stat().st_mtime)] if hist.exists() else None,
                min_entrenamiento=MIN_TR, semilla=SEMILLA, inicio=INICIO_VER, predictores=FEATS,
                calidad_nivel=[CFG.get("H0591", k) for k in ("nivel_min", "nivel_max", "horas_minimas_dia", "horas_clavado", "tolerancia_clavado")])


def cargar_cache():
    try:
        if json.loads(RUTA_FIRMA.read_text()) != firma():
            return None
        return (pd.read_csv(D_MOD / "predicciones_verificacion.csv", parse_dates=["ciclo", "fecha_objetivo"]),
                pd.read_csv(D_MOD / "shap_verificacion.csv", parse_dates=["ciclo"]))
    except Exception:
        return None


def verificar(T, doy, cache):
    n_shap = sum(v[1] == "todo" for v in MODELOS.values())
    cierre = pd.Timestamp(ahora_local().date()) - pd.Timedelta(days=DIAS_CIERRE)
    pred, expl = [], []
    for h in (1, 2, 3):
        y = f"q_h{h}"
        base = T.dropna(subset=FEATS + [y])
        for mes in pd.period_range(base.index.min(), base.index.max(), freq="M"):
            ini = mes.start_time
            tr = base[base.index + pd.Timedelta(days=h) < ini]
            te = base[(base.index >= ini) & (base.index <= mes.end_time)]
            if len(tr) < MIN_TR or te.empty or (INICIO_VER and ini < pd.Timestamp(INICIO_VER)):
                continue
            if cache is not None and mes.end_time < cierre:
                cp = cache[0][(cache[0].h == h) & (cache[0].ciclo >= ini) & (cache[0].ciclo <= mes.end_time)]
                ce = cache[1][(cache[1].h == h) & (cache[1].ciclo >= ini) & (cache[1].ciclo <= mes.end_time)]
                if len(cp) == len(te) and len(ce) == n_shap * len(te):
                    pred.append(cp)
                    expl.append(ce)
                    continue
            f = pd.DataFrame({"ciclo": te.index, "h": h, "fecha_objetivo": te.index + pd.Timedelta(days=h),
                              "obs": te[y].values, "pers": te.q0.values,
                              "clim": clim_en(doy, te.index + pd.Timedelta(days=h)), "n_entrenamiento": len(tr)})
            for clave in MODELOS:
                cols = COLS[MODELOS[clave][1]]
                mdl = crear(clave).fit(tr[cols], tr[y])
                f[clave] = mdl.predict(te[cols])
                if MODELOS[clave][1] == "todo":
                    base_shap, valores = explicar(mdl, te[cols])
                    e = pd.DataFrame(valores, columns=cols)
                    e.insert(0, "base", base_shap); e.insert(0, "modelo", clave); e.insert(0, "h", h); e.insert(0, "ciclo", te.index)
                    expl.append(e)
            pred.append(f)
    pred = pd.concat(pred, ignore_index=True).sort_values(["h", "ciclo"]).reset_index(drop=True)
    expl = pd.concat(expl, ignore_index=True).sort_values(["h", "modelo", "ciclo"]).reset_index(drop=True)
    return pred, expl


def tabla_metricas(pred):
    nombres = {"pers": "Persistencia", "clim": "Climatología", **{k: v[0] for k, v in MODELOS.items()}}
    return pd.DataFrame([dict(horizonte=h, modelo=n, desde=g.ciclo.min().date(), hasta=g.ciclo.max().date(),
                              **evaluar(g.obs, g[k]))
                         for h, g in pred.groupby("h") for k, n in nombres.items()])


def pronostico(T, doy, origen):
    listos = T.dropna(subset=FEATS)
    ult = listos.index.max()
    x = listos.loc[[ult]]
    out = dict(ciclo=ult, generado=ahora_local().strftime("%Y-%m-%d %H:%M"), origen=origen,
               x={c: float(x[c].iloc[0]) for c in FEATS}, horizontes={}, recientes=[], disponible=True)
    rec = listos.tail(10)
    rec_pred = {c: {} for c in rec.index}
    for h in (1, 2, 3):
        y = f"q_h{h}"
        base = T.dropna(subset=FEATS + [y])
        d = dict(fecha=ult + pd.Timedelta(days=h), pers=float(x.q0.iloc[0]),
                 clim=float(clim_en(doy, [ult + pd.Timedelta(days=h)])[0]), n_entrenamiento=len(base),
                 entrenamiento_desde=base.index.min(), entrenamiento_hasta=base.index.max(), shap={})
        for clave in MODELOS:
            cols = COLS[MODELOS[clave][1]]
            mdl = crear(clave).fit(base[cols], base[y])
            joblib.dump(mdl, D_MOD / f"modelo_{clave}_h{h}.joblib", compress=3)
            d[clave] = float(mdl.predict(x[cols])[0])
            pr = mdl.predict(rec[cols])
            for c, v in zip(rec.index, pr):
                rec_pred[c].setdefault(h, {})[clave] = float(v)
            if MODELOS[clave][1] == "todo":
                base_shap, valores = explicar(mdl, x[cols])
                d["shap"][clave] = dict(base=base_shap, valores={c: float(v) for c, v in zip(cols, valores[0])})
        out["horizontes"][h] = d
    for c in rec.index:
        out["recientes"].append(dict(ciclo=c, q0=float(rec.at[c, "q0"]),
                                     obs={h: (None if pd.isna(rec.at[c, f"q_h{h}"]) else float(rec.at[c, f"q_h{h}"])) for h in (1, 2, 3)},
                                     pred=rec_pred[c]))
    return out


def ejecutar():
    from threadpoolctl import threadpool_limits
    t0 = time.time()
    T, doy, origen = tabla_modelado()
    T.to_csv(D_MOD / "tabla_modelado.csv", float_format="%.4f")
    log.info("tabla de modelado (%s): %d ciclos, %d con predictores completos, %d con objetivo a 1 día",
             origen, len(T), len(T.dropna(subset=FEATS)), len(T.dropna(subset=FEATS + ["q_h1"])))
    with threadpool_limits(limits=NUCLEOS):
        pred, expl = verificar(T, doy, cargar_cache())
        pron = pronostico(T, doy, origen)
    RUTA_FIRMA.write_text(json.dumps(firma()))
    pred.to_csv(D_MOD / "predicciones_verificacion.csv", index=False, float_format="%.3f")
    expl.to_csv(D_MOD / "shap_verificacion.csv", index=False, float_format="%.3f")
    tabla_metricas(pred).to_csv(D_MOD / "metricas_verificacion.csv", index=False, float_format="%.3f")
    imp = expl.drop(columns=["ciclo", "base"]).groupby(["h", "modelo"]).agg(lambda s: s.abs().mean())
    imp.to_csv(D_MOD / "importancia_shap.csv", float_format="%.3f")
    escribir_json(D_MOD / "pronostico_actual.json", pron)
    seg = round(time.time() - t0, 1)
    log.info("pronóstico del ciclo %s listo en %.1f s", pd.Timestamp(pron["ciclo"]).date(), seg)
    return dict(modelos=True, ciclos=len(T.dropna(subset=FEATS + ["q_h1"])), verificados=len(pred),
                ciclo_pronostico=str(pd.Timestamp(pron["ciclo"]).date()), shap=True, segundos=seg)


if __name__ == "__main__":
    print(ejecutar())
