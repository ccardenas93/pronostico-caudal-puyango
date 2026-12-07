"""Comprensión de los datos (CRISP-DM) sobre tfm_datos_base."""
from pathlib import Path
import glob
import numpy as np
import pandas as pd
import xarray as xr
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

BASE = Path("/Volumes/T7 Shield/Tesis_Puyango/tfm_datos_base")
OUT = Path("/Volumes/T7 Shield/Tesis_Puyango/tfm_analisis/eda"); OUT.mkdir(parents=True, exist_ok=True)
EST = BASE / "estaciones"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
AZUL = "#1f4e79"; NARANJA = "#c55a11"; GRIS = "#7f7f7f"

ds = xr.open_mfdataset(sorted(glob.glob(str(BASE / "wrf_puyango" / "wrf_puyango_*.nc"))), combine="by_coords")
ciclos = pd.to_datetime(ds.ciclo.values)
ok3 = ds.prec_3h.notnull().any(["lat", "lon"]).compute().to_pandas()
ok3.index = ciclos

cal = pd.date_range(ciclos.min(), ciclos.max(), freq="D")
estado = pd.Series("sin carpeta", index=cal)
estado[ok3.index[ok3.all(axis=1)]] = "completo"
parcial = ok3.index[ok3.any(axis=1) & ~ok3.all(axis=1)]
estado[parcial] = "trihorario incompleto"
vacio = ok3.index[~ok3.any(axis=1)]
estado[vacio] = "carpeta sin trihorarios"
tab_estado = estado.groupby([estado.index.year, estado]).size().unstack(fill_value=0)
tab_estado["días del calendario"] = estado.groupby(estado.index.year).size()
tab_estado.to_csv(OUT / "wrf_completitud_por_anio.csv")
print("Completitud WRF por año:\n", tab_estado.to_string())
resumen_estado = estado.value_counts(); resumen_estado.to_csv(OUT / "wrf_completitud_total.csv")
print(resumen_estado.to_string())

cat = {"completo": 0, "trihorario incompleto": 1, "carpeta sin trihorarios": 2, "sin carpeta": 3}
colores = ["#1f4e79", "#6fa8dc", "#cc0000", "#eeeeee"]
anios = sorted(set(cal.year))
M = np.full((len(anios), 366), 3.0)
for d, e in estado.items():
    M[anios.index(d.year), d.dayofyear - 1] = cat[e]
fig, ax = plt.subplots(figsize=(7.5, 2.4))
ax.imshow(M, aspect="auto", cmap=matplotlib.colors.ListedColormap(colores), vmin=-0.5, vmax=3.5, interpolation="nearest")
ax.set_yticks(range(len(anios))); ax.set_yticklabels(anios)
meses = pd.date_range("2024-01-01", "2024-12-01", freq="MS")
ax.set_xticks([m.dayofyear - 1 for m in meses]); ax.set_xticklabels([m.strftime("%b") for m in meses])
ax.set_xlabel("Día del año"); ax.set_ylabel("Año")
from matplotlib.patches import Patch
ax.legend(handles=[Patch(color=c, label=l) for l, c in zip(cat, colores)], loc="upper center", bbox_to_anchor=(0.5, -0.32), ncol=4, frameon=False, fontsize=8)
fig.tight_layout(); fig.savefig(OUT / "fig_wrf_calendario_disponibilidad.png", dpi=200); plt.close(fig)

curvas = {
    "informe_2024": lambda h: 22.8726 * np.power(np.clip(h + 0.50, 0, None), 2.34927),
    "banadih": lambda h: 11.868 * np.power(np.clip(h + 0.832, 0, None), 2.723),
}
qm = pd.read_csv(EST / "banadih_convencionales_2026-11-07/H0591_manual_126301601h_CAUDAL_INST.csv", parse_dates=["fecha_local"])
qm_d = qm.set_index("fecha_local").valor.resample("D").mean().rename("q_manual")
hm = pd.read_csv(EST / "banadih_convencionales_2026-11-07/H0591_manual_014101601h_NIVEL_INST.csv", parse_dates=["fecha_local"])
hm_d = hm.set_index("fecha_local").valor.resample("D").mean().rename("h_manual")
va = pd.read_csv(EST / "H0591_PUYANGO_CPTO_MILITAR/H0591_nivel_horario_EHA_2017_2024.csv", parse_dates=["FECHA"])
va = va.set_index("FECHA").iloc[:, 2].rename("h"); va.index = va.index + pd.Timedelta(hours=5)
vb = pd.read_csv(EST / "banadih_2026-11-07/H0591_automatica_014100401h_NIVEL_DEL_AGUA_PROM.csv", parse_dates=["fecha_local"])
vb = vb.set_index("fecha_local").valor.rename("h")
h_auto = pd.concat([va[va.index < "2023-11-06"], vb[vb.index >= "2023-11-06"]]).sort_index()
h_auto = h_auto[(h_auto >= 0) & (h_auto <= 7)]
n_fuera = int((h_auto > 5.20).sum())
h_auto_d = h_auto.resample("D").mean()
cob_h = h_auto.resample("D").count() / 24
h_auto_d[cob_h < 0.5] = np.nan
q_auto = pd.DataFrame({k: fn(h_auto_d) for k, fn in curvas.items()})
q_auto.columns = [f"q_auto_{k}" for k in q_auto.columns]

serie = pd.concat([qm_d, hm_d, h_auto_d.rename("h_auto"), q_auto], axis=1).sort_index()
serie.to_csv(OUT / "H0591_series_diarias_1965_2026.csv")

emp = serie.loc["2017-04-01":"2018-05-31"].dropna(subset=["q_manual", "q_auto_informe_2024"])
res_emp = {}
for k in curvas:
    r = emp[f"q_auto_{k}"] / emp.q_manual
    res_emp[k] = dict(n=len(emp), razon_mediana=r.median(), razon_p10=r.quantile(.1), razon_p90=r.quantile(.9),
                      corr=emp[f"q_auto_{k}"].corr(emp.q_manual), sesgo_pct=100 * (emp[f"q_auto_{k}"].mean() / emp.q_manual.mean() - 1))
res_emp = pd.DataFrame(res_emp).T; res_emp.to_csv(OUT / "H0591_empalme_curvas_2017_2018.csv")
print("Empalme caudal manual vs nivel automático convertido (2017-04 a 2018-05):\n", res_emp.round(3).to_string())
dif_h = (emp.h_auto - emp.h_manual) if "h_manual" in emp else None
print("Diferencia nivel automático - manual en el empalme: mediana %.3f m, p10 %.3f, p90 %.3f" % (dif_h.median(), dif_h.quantile(.1), dif_h.quantile(.9)))
print("Días con nivel automático medio > 5,20 m (fuera del rango de la curva del informe):", int((h_auto_d > 5.2).sum()), "; horas > 5,20:", n_fuera)

q_final = serie.q_manual.combine_first(serie.q_auto_informe_2024).rename("q")
cob = pd.DataFrame({
    "caudal manual": serie.q_manual.groupby(serie.index.year).apply(lambda s: s.notna().mean() * 100),
    "nivel automático": serie.h_auto.groupby(serie.index.year).apply(lambda s: s.notna().mean() * 100),
    "caudal combinado": q_final.groupby(q_final.index.year).apply(lambda s: s.notna().mean() * 100),
}).round(0)
cob.to_csv(OUT / "H0591_cobertura_anual.csv")
print("Cobertura anual (%):\n", cob.loc[2015:].to_string())
q_final.to_csv(OUT / "H0591_caudal_diario_combinado.csv")

fig, ax = plt.subplots(figsize=(7.5, 2.8))
s = serie.loc["2017-01-01":]
ax.plot(s.index, s.q_auto_banadih, color=GRIS, lw=.6, label="Nivel automático × curva de la base")
ax.plot(s.index, s.q_auto_informe_2024, color=AZUL, lw=.6, label="Nivel automático × curva del informe de 2024")
ax.plot(s.index, s.q_manual, color=NARANJA, lw=.8, label="Caudal manual (cuatro lecturas diarias)")
ax.axvspan(pd.Timestamp("2019-06-19"), pd.Timestamp("2024-03-13"), color="#f0f0f0", zorder=0, label="Archivo WRF disponible")
ax.set_ylabel("Caudal medio diario (m³/s)"); ax.set_yscale("log"); ax.legend(frameon=False, fontsize=7.5, ncol=2, loc="upper right")
fig.tight_layout(); fig.savefig(OUT / "fig_H0591_hidrograma_2017_2026.png", dpi=200); plt.close(fig)

fig, ax = plt.subplots(figsize=(3.6, 3.4))
ax.scatter(emp.q_manual, emp.q_auto_banadih, s=8, color=GRIS, alpha=.6, label="Curva de la base")
ax.scatter(emp.q_manual, emp.q_auto_informe_2024, s=8, color=AZUL, alpha=.6, label="Curva del informe de 2024")
lim = max(emp.q_manual.max(), emp.q_auto_banadih.max()) * 1.05
ax.plot([0, lim], [0, lim], color="k", lw=.8, ls="--"); ax.set_xlim(0, lim); ax.set_ylim(0, lim)
ax.set_xlabel("Caudal manual (m³/s)"); ax.set_ylabel("Nivel automático convertido (m³/s)"); ax.legend(frameon=False, fontsize=8)
fig.tight_layout(); fig.savefig(OUT / "fig_H0591_empalme_curvas.png", dpi=200); plt.close(fig)

for cod in ["M5136_EMA", "M0754_EMA"]:
    m = pd.read_csv(EST / f"H0591_PUYANGO_CPTO_MILITAR/{cod}.csv", parse_dates=["Date"]).set_index("Date")
    c = m.PRECIPITACION.groupby(m.index.year).apply(lambda s: round(s.notna().mean() * 100))
    print(cod, "precipitación diaria válida por año (%):", c.to_dict())
    c.to_csv(OUT / f"{cod}_cobertura_anual.csv")
print("listo ->", OUT)
