"""Verificación de la precipitación, temperatura y humedad del WRF frente a las."""
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE = Path("/Volumes/T7 Shield/Tesis_Puyango/tfm_datos_base")
AGG = Path("/Volumes/T7 Shield/Tesis_Puyango/tfm_analisis/agregados")
OUT = Path("/Volumes/T7 Shield/Tesis_Puyango/tfm_analisis/verificacion"); OUT.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
AZUL = "#1f4e79"; NARANJA = "#c55a11"; GRIS = "#7f7f7f"

px = pd.read_csv(AGG / "wrf_pixel_estaciones_3h.csv", parse_dates=["ciclo", "valido_local"])

def obs(cod):
    carpeta = "H0591_PUYANGO_CPTO_MILITAR"
    m = pd.read_csv(BASE / f"estaciones/{carpeta}/{cod}_EMA.csv", parse_dates=["Date"]).set_index("Date")
    return m

def diaria_wrf(cod, dia, ventana):
    d = px[px.estacion == cod].copy()
    if ventana == "07-07":
        lo, hi = {1: (3, 10), 2: (11, 18), 3: (19, 25)}[dia]
        s = d[(d.paso >= lo) & (d.paso <= hi)].groupby("ciclo").agg(prec=("prec", "sum"), n=("prec", "count"), temp=("temp", "mean"), hr=("hr", "mean"))
        s = s[s.n == hi - lo + 1]
        s.index = s.index + pd.Timedelta(days=dia - 1)
    else:
        d["fecha_dia"] = (d.valido_local - pd.Timedelta(hours=1)).dt.normalize()
        d = d[d.fecha_dia == d.ciclo + pd.Timedelta(days=dia - 1)]
        s = d.groupby("ciclo").agg(prec=("prec", "sum"), n=("prec", "count"), temp=("temp", "mean"), hr=("hr", "mean"))
        s = s[s.n == 8]
        s.index = s.index + pd.Timedelta(days=dia - 1)
    return s

def metricas(o, p):
    j = pd.DataFrame({"o": o, "p": p}).dropna()
    if len(j) < 30:
        return dict(n=len(j))
    out = dict(n=len(j), media_obs=j.o.mean(), media_wrf=j.p.mean(), razon_medias=j.p.mean() / j.o.mean(),
               sesgo_mm=(j.p - j.o).mean(), mae=(j.p - j.o).abs().mean(), corr=j.o.corr(j.p))
    for umbral in (1, 10, 20):
        a = ((j.o >= umbral) & (j.p >= umbral)).sum(); b = ((j.o < umbral) & (j.p >= umbral)).sum(); c = ((j.o >= umbral) & (j.p < umbral)).sum()
        out[f"POD_{umbral}"] = a / (a + c) if a + c else np.nan
        out[f"FAR_{umbral}"] = b / (a + b) if a + b else np.nan
        out[f"CSI_{umbral}"] = a / (a + b + c) if a + b + c else np.nan
        out[f"n_obs_ge_{umbral}"] = int((j.o >= umbral).sum())
    return out

filas = []
for cod in ("M5136", "M0754"):
    o = obs(cod)
    po = o.PRECIPITACION
    for dia in (1, 2, 3):
        for ventana in ("07-07", "calendario"):
            w = diaria_wrf(cod, dia, ventana)
            for desfase in (0, 1):
                p = w.prec.copy(); p.index = p.index + pd.Timedelta(days=desfase)
                m = metricas(po, p); m.update(estacion=cod, dia=dia, ventana=ventana, desfase_dias=desfase); filas.append(m)
tab = pd.DataFrame(filas)
cols = ["estacion", "dia", "ventana", "desfase_dias", "n", "media_obs", "media_wrf", "razon_medias", "sesgo_mm", "mae", "corr", "POD_1", "FAR_1", "CSI_1", "POD_10", "FAR_10", "CSI_10", "POD_20", "FAR_20", "CSI_20", "n_obs_ge_10"]
tab = tab[[c for c in cols if c in tab.columns]]
tab.to_csv(OUT / "verificacion_precipitacion_todas_las_variantes.csv", index=False)

print("=== M5136, día 1: qué alineación se ajusta mejor ===")
print(tab[(tab.estacion == "M5136") & (tab.dia == 1)].sort_values("corr", ascending=False)[["ventana", "desfase_dias", "n", "razon_medias", "corr", "mae", "POD_10", "FAR_10"]].round(3).to_string(index=False))
mejor = tab[(tab.estacion == "M5136") & (tab.dia == 1)].sort_values("corr", ascending=False).iloc[0]
VENT, DESF = mejor.ventana, int(mejor.desfase_dias)
print(f"\nAlineación elegida: ventana {VENT}, desfase {DESF} día(s)")

principal = tab[(tab.ventana == VENT) & (tab.desfase_dias == DESF)].copy()
principal.to_csv(OUT / "verificacion_precipitacion_por_horizonte.csv", index=False)
print("\n=== Verificación por estación y día de pronóstico (suma de trihorarios) ===")
print(principal[["estacion", "dia", "n", "media_obs", "media_wrf", "razon_medias", "corr", "mae", "POD_1", "FAR_1", "POD_10", "FAR_10", "CSI_10", "n_obs_ge_10"]].round(2).to_string(index=False))

filas_t = []
for cod in ("M5136", "M0754"):
    o = obs(cod)
    for dia in (1, 2, 3):
        w = diaria_wrf(cod, dia, VENT); w.index = w.index + pd.Timedelta(days=DESF)
        for var, col in (("temp", "TEMPERATURA"), ("hr", "HR")):
            j = pd.DataFrame({"o": o[col], "p": w[var]}).dropna()
            if len(j) >= 30:
                filas_t.append(dict(estacion=cod, dia=dia, variable=var, n=len(j), media_obs=j.o.mean(), media_wrf=j.p.mean(), sesgo=(j.p - j.o).mean(), mae=(j.p - j.o).abs().mean(), corr=j.o.corr(j.p)))
tt = pd.DataFrame(filas_t); tt.to_csv(OUT / "verificacion_temp_hr_por_horizonte.csv", index=False)
print("\n=== Temperatura y humedad ===\n", tt.round(2).to_string(index=False))

w1 = diaria_wrf("M5136", 1, VENT); w1.index = w1.index + pd.Timedelta(days=DESF)
j = pd.DataFrame({"obs": obs("M5136").PRECIPITACION, "wrf": w1.prec}).dropna()
mens = j.groupby(j.index.month).agg(obs=("obs", "mean"), wrf=("wrf", "mean"), n=("obs", "size")); mens["razon"] = mens.wrf / mens.obs
mens.to_csv(OUT / "verificacion_M5136_dia1_por_mes.csv"); print("\n=== M5136 día 1 por mes (mm/día) ===\n", mens.round(2).to_string())

fig, axes = plt.subplots(1, 2, figsize=(7.5, 3.4))
ax = axes[0]
ax.scatter(j.obs, j.wrf, s=7, alpha=.5, color=AZUL)
lim = max(j.obs.max(), j.wrf.max()) * 1.05
ax.plot([0, lim], [0, lim], color=GRIS, ls="--", lw=.8); ax.set_xlim(0, lim); ax.set_ylim(0, lim)
ax.set_xlabel("Precipitación observada M5136 (mm/día)"); ax.set_ylabel("Precipitación WRF, día 1 (mm/día)")
ax.set_title(f"n = {len(j)}, r = {j.obs.corr(j.wrf):.2f}, razón de medias = {j.wrf.mean()/j.obs.mean():.2f}", fontsize=8)
ax = axes[1]
meses = ["E", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]
ax.bar(np.arange(1, 13) - 0.2, mens.reindex(range(1, 13)).obs, width=.4, color=NARANJA, label="Observada")
ax.bar(np.arange(1, 13) + 0.2, mens.reindex(range(1, 13)).wrf, width=.4, color=AZUL, label="WRF día 1")
ax.set_xticks(range(1, 13)); ax.set_xticklabels(meses); ax.set_ylabel("Precipitación media (mm/día)"); ax.legend(frameon=False)
fig.tight_layout(); fig.savefig(OUT / "fig_verificacion_M5136_dia1.png", dpi=200); plt.close(fig)

fig, axes = plt.subplots(1, 3, figsize=(7.5, 2.6))
p5 = principal[principal.estacion == "M5136"].set_index("dia")
for ax, (col, lab) in zip(axes, (("corr", "Correlación"), ("razon_medias", "Razón de medias WRF/obs"), ("CSI_10", "CSI (≥ 10 mm/día)"))):
    ax.bar(p5.index, p5[col], color=AZUL, width=.6); ax.set_xticks([1, 2, 3]); ax.set_xticklabels(["Día 1", "Día 2", "Día 3"]); ax.set_title(lab, fontsize=9)
    if col == "razon_medias": ax.axhline(1, color=GRIS, lw=.8, ls="--")
fig.tight_layout(); fig.savefig(OUT / "fig_verificacion_por_horizonte.png", dpi=200); plt.close(fig)
print("listo ->", OUT)
