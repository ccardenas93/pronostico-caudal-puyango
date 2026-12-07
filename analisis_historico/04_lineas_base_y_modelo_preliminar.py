"""Caudal diario de H0591, líneas base y modelos preliminares a 1, 2 y 3 días."""
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor, HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

EDA = Path("/Volumes/T7 Shield/Tesis_Puyango/tfm_analisis/eda")
AGG = Path("/Volumes/T7 Shield/Tesis_Puyango/tfm_analisis/agregados")
OUT = Path("/Volumes/T7 Shield/Tesis_Puyango/tfm_analisis/modelos"); OUT.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
AZUL = "#1f4e79"; NARANJA = "#c55a11"; GRIS = "#7f7f7f"; VERDE = "#38761d"
SEMILLA = 7
FIN_ENTRENAMIENTO = "2022-12-31"

ser = pd.read_csv(EDA / "H0591_series_diarias_1965_2026.csv", index_col=0, parse_dates=True)
q = ser.q_manual.combine_first(ser.q_auto_informe_2024).rename("q")
q_sens = ser.q_manual.combine_first(ser.q_auto_banadih).rename("q")
clim_base = ser.q_manual.loc["1965":"2018"]
doy = clim_base.groupby(clim_base.index.dayofyear).mean()
doy = pd.concat([doy.iloc[-15:], doy, doy.iloc[:15]]).rolling(31, center=True).mean().iloc[15:-15]
clim = pd.Series(doy.reindex(q.index.dayofyear).values, index=q.index, name="clim")

wd = pd.read_csv(AGG / "wrf_cuenca_H0591_diario.csv", parse_dates=["ciclo"])
W = wd.pivot(index="ciclo", columns="dia", values=["prec", "temp", "hr", "pmax"])
W.columns = [f"{v}_d{d}" for v, d in W.columns]
W["prec_acum_d12"] = W.prec_d1 + W.prec_d2
W["prec_acum_d123"] = W.prec_d1 + W.prec_d2 + W.prec_d3

def tabla(qs):
    X = pd.DataFrame(index=W.index)
    X["q0"] = qs.reindex(W.index)
    for k in (1, 2, 3):
        X[f"q_m{k}"] = qs.shift(k).reindex(W.index)
    X["q_media7"] = qs.rolling(7).mean().reindex(W.index)
    X["q_delta1"] = X.q0 - X.q_m1
    X["clim0"] = clim.reindex(W.index)
    X["sin_doy"] = np.sin(2 * np.pi * W.index.dayofyear / 365.25); X["cos_doy"] = np.cos(2 * np.pi * W.index.dayofyear / 365.25)
    X = X.join(W)
    Y = pd.DataFrame({f"q_h{h}": qs.shift(-h).reindex(W.index) for h in (1, 2, 3)})
    return X, Y
X, Y = tabla(q)
VARS_HIDRO = ["q0", "q_m1", "q_m2", "q_m3", "q_media7", "q_delta1", "clim0", "sin_doy", "cos_doy"]
VARS_WRF = [c for c in W.columns]

def nse(o, p): return 1 - ((p - o) ** 2).sum() / ((o - o.mean()) ** 2).sum()
def kge(o, p):
    r = np.corrcoef(o, p)[0, 1]; a = p.std() / o.std(); b = p.mean() / o.mean()
    return 1 - np.sqrt((r - 1) ** 2 + (a - 1) ** 2 + (b - 1) ** 2)
def rmse(o, p): return float(np.sqrt(((p - o) ** 2).mean()))
def pbias(o, p): return float(100 * (p - o).sum() / o.sum())
def evaluar(o, p):
    j = pd.DataFrame({"o": o, "p": p}).dropna()
    alto = j[j.o >= j.o.quantile(0.9)]
    return dict(n=len(j), NSE=nse(j.o, j.p), KGE=kge(j.o, j.p), RMSE=rmse(j.o, j.p), PBIAS=pbias(j.o, j.p),
                NSE_alto=nse(alto.o, alto.p) if len(alto) > 10 else np.nan, RMSE_alto=rmse(alto.o, alto.p) if len(alto) > 10 else np.nan, n_alto=len(alto))

resultados = []; pred_test = {}
for h in (1, 2, 3):
    y = Y[f"q_h{h}"]
    base = pd.concat([X, y.rename("y")], axis=1)
    tr = base.loc[:FIN_ENTRENAMIENTO].dropna(); te = base.loc[pd.Timestamp(FIN_ENTRENAMIENTO) + pd.Timedelta(days=1):].dropna()
    print(f"\nHorizonte {h} día(s): entrenamiento n={len(tr)} ({tr.index.min().date()} a {tr.index.max().date()}), prueba n={len(te)} ({te.index.min().date()} a {te.index.max().date()})")
    resultados.append(dict(horizonte=h, modelo="Persistencia", **evaluar(te.y, te.q0)))
    resultados.append(dict(horizonte=h, modelo="Climatología", **evaluar(te.y, clim.reindex(te.index + pd.Timedelta(days=h)).values)))
    pred_test[(h, "Persistencia")] = te.q0
    for nombre, cols in (("solo caudal", VARS_HIDRO), ("caudal + WRF", VARS_HIDRO + VARS_WRF)):
        for alg, mdl in (("random forest", RandomForestRegressor(n_estimators=500, min_samples_leaf=3, max_features=0.5, random_state=SEMILLA, n_jobs=-1)),
                         ("gradient boosting", HistGradientBoostingRegressor(max_iter=400, learning_rate=0.04, max_leaf_nodes=15, min_samples_leaf=10, l2_regularization=1.0, random_state=SEMILLA))):
            mdl.fit(tr[cols], tr.y)
            p = pd.Series(mdl.predict(te[cols]), index=te.index)
            r = evaluar(te.y, p); r.update(horizonte=h, modelo=f"{alg}, {nombre}"); resultados.append(r)
            pred_test[(h, f"{alg}, {nombre}")] = p
            if nombre == "caudal + WRF" and alg == "gradient boosting":
                imp = permutation_importance(mdl, te[cols], te.y, n_repeats=20, random_state=SEMILLA, scoring="neg_root_mean_squared_error")
                pd.Series(imp.importances_mean, index=cols).sort_values(ascending=False).to_csv(OUT / f"importancia_permutacion_h{h}.csv")
    pred_test[(h, "obs")] = te.y

res = pd.DataFrame(resultados)[["horizonte", "modelo", "n", "NSE", "KGE", "RMSE", "PBIAS", "NSE_alto", "RMSE_alto", "n_alto"]]
res.to_csv(OUT / "metricas_prueba_2023_2024.csv", index=False)
print("\n=== Métricas en el período de prueba (2023-01 a 2024-03) ===")
print(res.round(3).to_string(index=False))

X2, Y2 = tabla(q_sens); sens = []
for h in (1, 2, 3):
    base = pd.concat([X2, Y2[f"q_h{h}"].rename("y")], axis=1)
    tr = base.loc[:FIN_ENTRENAMIENTO].dropna(); te = base.loc[pd.Timestamp(FIN_ENTRENAMIENTO) + pd.Timedelta(days=1):].dropna()
    cols = VARS_HIDRO + VARS_WRF
    mdl = HistGradientBoostingRegressor(max_iter=400, learning_rate=0.04, max_leaf_nodes=15, min_samples_leaf=10, l2_regularization=1.0, random_state=SEMILLA).fit(tr[cols], tr.y)
    r = evaluar(te.y, pd.Series(mdl.predict(te[cols]), index=te.index)); r.update(horizonte=h, modelo="gradient boosting, caudal + WRF (curva de la base)"); sens.append(r)
    sens.append(dict(horizonte=h, modelo="Persistencia (curva de la base)", **evaluar(te.y, te.q0)))
pd.DataFrame(sens).to_csv(OUT / "metricas_sensibilidad_curva.csv", index=False)
print("\n=== Sensibilidad a la curva de descarga ===\n", pd.DataFrame(sens)[["horizonte", "modelo", "NSE", "KGE", "PBIAS"]].round(3).to_string(index=False))

fig, axes = plt.subplots(1, 2, figsize=(7.5, 2.8))
orden = ["Persistencia", "Climatología", "random forest, solo caudal", "gradient boosting, solo caudal", "random forest, caudal + WRF", "gradient boosting, caudal + WRF"]
colores = [GRIS, "#bbbbbb", "#9fc5e8", "#6fa8dc", NARANJA, AZUL]
for ax, met in zip(axes, ("NSE", "KGE")):
    for k, (m, c) in enumerate(zip(orden, colores)):
        v = res[res.modelo == m].set_index("horizonte")[met].reindex([1, 2, 3])
        ax.bar(np.arange(3) + (k - 2.5) * 0.13, v.values, width=0.13, color=c, label=m if met == "NSE" else None)
    ax.set_xticks(range(3)); ax.set_xticklabels(["1 día", "2 días", "3 días"]); ax.set_ylabel(met); ax.axhline(0, color="k", lw=.5)
    ax.set_ylim(min(-0.2, float(res[met].min()) - 0.05), 1)
fig.legend(loc="lower center", ncol=3, frameon=False, fontsize=7.5, bbox_to_anchor=(0.5, -0.02))
fig.tight_layout(rect=(0, 0.12, 1, 1)); fig.savefig(OUT / "fig_metricas_por_horizonte.png", dpi=200); plt.close(fig)

fig, ax = plt.subplots(figsize=(7.5, 2.8))
o = pred_test[(1, "obs")]
ax.plot(o.index, o, color="k", lw=.9, label="Observado")
ax.plot(o.index, pred_test[(1, "Persistencia")], color=GRIS, lw=.7, label="Persistencia")
ax.plot(o.index, pred_test[(1, "gradient boosting, caudal + WRF")], color=AZUL, lw=.8, label="Gradient boosting, caudal + WRF")
ax.set_ylabel("Caudal medio diario (m³/s)"); ax.set_title("Pronóstico a un día en el período de prueba", fontsize=9); ax.legend(frameon=False, fontsize=8)
fig.tight_layout(); fig.savefig(OUT / "fig_hidrograma_prueba_h1.png", dpi=200); plt.close(fig)

imp = pd.read_csv(OUT / "importancia_permutacion_h1.csv", index_col=0).iloc[:, 0].head(12)
fig, ax = plt.subplots(figsize=(4.2, 3.0))
ax.barh(imp.index[::-1], imp.values[::-1], color=[AZUL if i in VARS_WRF else NARANJA for i in imp.index[::-1]])
ax.set_xlabel("Aumento del RMSE al permutar (m³/s)"); ax.set_title("Importancia por permutación, 1 día", fontsize=9)
fig.tight_layout(); fig.savefig(OUT / "fig_importancia_h1.png", dpi=200); plt.close(fig)
X.join(Y).to_csv(OUT / "tabla_modelado_ciclo_horizonte.csv")
print("listo ->", OUT)
