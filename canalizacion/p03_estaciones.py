"""Series de las estaciones desde BANADIH: caudal diario de H0591 y precipitación de la cuenca."""

import logging
import shutil

import numpy as np
import pandas as pd

from .comun import (CFG, D_EST, D_HIST, D_WRF, DESFASE_UTC, ESTACIONES, NEMONICO_PREC, ahora_local,
                    caudal, registro)

log = registro("estaciones")
H = CFG["H0591"]


def consulta(sql):
    from banadih import con_db
    logging.getLogger("banadih").setLevel(logging.WARNING)
    return con_db.query_to_dataframe(sql, params=con_db.paramsHIST)


def nivel_automatico():
    df = consulta(f"""SELECT fecha_toma_dato AS fecha_utc, "1h" AS valor
                      FROM automaticas._{H['nemonico_nivel']}
                      WHERE id_estacion = {H.getint('id_automatica')} ORDER BY fecha_toma_dato;""")
    s = pd.Series(pd.to_numeric(df.valor, errors="coerce").values,
                  index=pd.to_datetime(df.fecha_utc) - DESFASE_UTC, name="h").dropna()
    s = s[~s.index.duplicated()].sort_index()
    s.index.name = "fecha_local"
    return s


def caudal_manual():
    cache = D_EST / "H0591_manual_caudal.csv"
    if not cache.exists():
        shutil.copy(H["csv_caudal_manual"], cache)
    qm = pd.read_csv(cache, encoding="utf-8-sig", parse_dates=["fecha_local"])
    return pd.to_numeric(qm.set_index("fecha_local").valor, errors="coerce").resample("D").mean().rename("q_manual")


def sensor_clavado(s, horas, tol):
    marca = pd.Series(False, index=s.index)
    vent = s.rolling(f"{horas}h")
    quieto = ((vent.max() - vent.min()) <= tol + 1e-6) & (vent.count() >= 0.7 * horas)
    fines = s.index[quieto.values]
    if len(fines) == 0:
        return marca
    inicios = fines - pd.Timedelta(hours=horas)
    a, b = inicios[0], fines[0]
    for i0, f0 in zip(inicios[1:], fines[1:]):
        if i0 <= b:
            b = f0
        else:
            marca[(s.index > a) & (s.index <= b)] = True
            a, b = i0, f0
    marca[(s.index > a) & (s.index <= b)] = True
    return marca


def registro_calidad(h, motivo):
    filas = []
    d = pd.DataFrame({"h": h, "motivo": motivo})
    d = d[d.motivo != ""]
    if len(d):
        salto = (d.index.to_series().diff() > pd.Timedelta(hours=6)) | (d.motivo != d.motivo.shift())
        for _, g in d.groupby(salto.cumsum()):
            filas.append(dict(motivo=g.motivo.iloc[0], inicio=g.index.min(), fin=g.index.max(), horas=len(g),
                              nivel_min=g.h.min(), nivel_max=g.h.max()))
    return pd.DataFrame(filas, columns=["motivo", "inicio", "fin", "horas", "nivel_min", "nivel_max"])


def series_h0591():
    hoy = pd.Timestamp(ahora_local().date())
    h = nivel_automatico()
    n_bruto = len(h)
    fuera_rango = (h < H.getfloat("nivel_min")) | (h > H.getfloat("nivel_max"))
    horas_clav, tol_clav = H.getint("horas_clavado"), H.getfloat("tolerancia_clavado")
    clavado = pd.Series(False, index=h.index)
    clavado[~fuera_rango] = sensor_clavado(h[~fuera_rango], horas_clav, tol_clav).values
    motivo = pd.Series("", index=h.index)
    motivo[fuera_rango] = "fuera de rango"
    motivo[clavado] = "sensor clavado"
    pd.DataFrame({"h": h, "motivo_descarte": motivo}).to_csv(D_EST / "H0591_nivel_horario.csv", float_format="%.3f")
    calidad = registro_calidad(h, motivo)
    calidad.to_csv(D_EST / "H0591_control_calidad.csv", index=False, float_format="%.3f")
    en_rango = h[~fuera_rango]
    ok = h[motivo == ""]
    cuenta_antes = en_rango.resample("D").count()
    cuenta = ok.resample("D").count().reindex(cuenta_antes.index, fill_value=0)
    dias_perdidos = int(((cuenta_antes >= H.getint("horas_minimas_dia")) & (cuenta < H.getint("horas_minimas_dia")))[:hoy - pd.Timedelta(days=1)].sum())
    h_d = ok.resample("D").mean().reindex(cuenta.index)
    h_d[cuenta < H.getint("horas_minimas_dia")] = np.nan
    h_d = h_d[h_d.index < hoy]
    cuenta = cuenta[cuenta.index < hoy]

    hist = D_HIST / "H0591_series_diarias_1965_2026.csv"
    if hist.exists():
        hh = pd.read_csv(hist, index_col=0, parse_dates=True).h_auto.dropna()
        h_d = pd.concat([hh[hh.index < h_d.index.min()], h_d])

    qm = caudal_manual()
    idx = pd.date_range(min(qm.index.min(), h_d.index.min()), hoy - pd.Timedelta(days=1), freq="D", name="fecha")
    s = pd.DataFrame(index=idx)
    s["q_manual"] = qm.reindex(idx)
    s["h_auto"] = h_d.reindex(idx)
    s["horas_validas"] = cuenta.reindex(idx)
    s["q_auto_informe_2024"] = caudal(s.h_auto)
    s["q"] = s.q_manual.combine_first(s.q_auto_informe_2024)

    base = s.q_manual.loc["1965":"2018"]
    doy = base.groupby(base.index.dayofyear).mean()
    doy = pd.concat([doy.iloc[-15:], doy, doy.iloc[:15]]).rolling(31, center=True).mean().iloc[15:-15]
    doy.rename("clim").rename_axis("dia_del_anio").to_csv(D_EST / "H0591_clim_doy.csv", float_format="%.2f")
    s["clim"] = doy.reindex(idx.dayofyear).values
    s.to_csv(D_EST / "H0591_series_diarias.csv", float_format="%.3f")

    ult = h.index.max()
    ult72 = ok[ok.index > ult - pd.Timedelta(hours=72)]
    plano = bool(len(ult72) >= 24 and ult72.std() < 0.005)
    sobre_curva = int((ok > H.getfloat("nivel_max_curva")).sum())
    tramos = [dict(inicio=r.inicio.strftime("%Y-%m-%d %H:%M"), fin=r.fin.strftime("%Y-%m-%d %H:%M"), horas=int(r.horas),
                   nivel_min=float(r.nivel_min), nivel_max=float(r.nivel_max))
              for r in calidad[calidad.motivo == "sensor clavado"].itertuples()]
    res = dict(horas_nivel=n_bruto, horas_descartadas=n_bruto - len(ok), horas_sobre_curva=sobre_curva,
               horas_fuera_de_rango=int(fuera_rango.sum()), horas_sensor_clavado=int(clavado.sum()),
               dias_descartados_por_sensor_clavado=dias_perdidos, tramos_sensor_clavado=tramos,
               regla_sensor_clavado=dict(horas=horas_clav, tolerancia_m=tol_clav),
               ultimo_nivel=ult.strftime("%Y-%m-%d %H:%M"), ultimo_valor=float(h.iloc[-1]),
               horas_de_retraso=round((pd.Timestamp(ahora_local()) - ult).total_seconds() / 3600, 1),
               sensor_plano_72h=plano, dias_con_caudal_auto=int(s.q_auto_informe_2024.notna().sum()),
               ultimo_dia_con_caudal=str(s.q.last_valid_index().date()))
    log.info("H0591: %d horas de nivel (%d fuera de rango, %d con el sensor clavado), último dato %s (%.2f m), %d días con caudal automático",
             n_bruto, res["horas_fuera_de_rango"], res["horas_sensor_clavado"], res["ultimo_nivel"], res["ultimo_valor"], res["dias_con_caudal_auto"])
    if plano:
        log.warning("H0591: el nivel no ha variado en las últimas 72 horas con dato; revisar el sensor")
    return res


def inicio_archivo_wrf():
    fechas = [pd.read_csv(r, usecols=["fecha"], dtype=str).fecha.min()
              for r in (D_WRF / "inventario_ciclos.csv", D_HIST / "inventario_extraccion.csv") if r.exists()]
    return (pd.Timestamp(min(fechas)) - pd.Timedelta(days=3)).strftime("%Y-%m-%d") if fechas else "2019-06-01"


def precipitacion_cuenca():
    desde = inicio_archivo_wrf()
    series, res = {}, {}
    for cod, e in ESTACIONES.items():
        if e.get("tipo") != "meteo":
            continue
        df = consulta(f"""SELECT fecha_toma_dato AS fecha_utc, "1h" AS valor FROM automaticas._{NEMONICO_PREC}
                          WHERE id_estacion = {e['id']} AND fecha_toma_dato >= '{desde}' ORDER BY fecha_toma_dato;""")
        v = pd.Series(pd.to_numeric(df.valor, errors="coerce").values, index=pd.to_datetime(df.fecha_utc) - DESFASE_UTC).dropna()
        v = v[~v.index.duplicated()].sort_index()
        v = v[(v >= 0) & (v <= 120)]
        if v.empty:
            continue
        dia = (v.index + pd.Timedelta(hours=2) - pd.Timedelta(seconds=1)).normalize()
        g = v.groupby(dia).agg(["sum", "count"])
        d = g["sum"].where(g["count"] >= 22).dropna()
        series[cod] = d
        res[cod] = dict(dias=int(len(d)), desde=str(d.index.min().date()), hasta=str(d.index.max().date()))
        log.info("%s: %d días con precipitación (%s a %s)", cod, len(d), res[cod]["desde"], res[cod]["hasta"])
    t = pd.DataFrame(series).sort_index(); t.index.name = "fecha"
    t.to_csv(D_EST / "precipitacion_diaria.csv", float_format="%.2f")
    return res


def ejecutar():
    return dict(h0591=series_h0591(), precipitacion=precipitacion_cuenca())


if __name__ == "__main__":
    print(ejecutar())
