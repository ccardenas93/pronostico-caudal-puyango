"""Pruebas de las convenciones y métricas de la canalización."""
import sys
import unittest
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from canalizacion import comun
from canalizacion.p01_ingesta_wrf import paso_de
from canalizacion.p02_agregar_cuenca import diario_desde_3h
from canalizacion.p03_estaciones import registro_calidad, sensor_clavado


class Convenciones(unittest.TestCase):
    def test_pasos_del_ciclo(self):
        d = datetime(2026, 11, 10)
        self.assertEqual(paso_de("2026-11-09_22h00p.tif", d), 0)
        self.assertEqual(paso_de("2026-11-10_01h00_temperatura.tif", d), 1)
        self.assertEqual(paso_de("2026-11-10_22h00_humedad.tif", d), 8)
        self.assertEqual(paso_de("2026-11-13_01h00p.tif", d), 25)
        self.assertIsNone(paso_de("2026-11-13_04h00p.tif", d))
        self.assertIsNone(paso_de("2026-11-10_02h00p.tif", d))
        self.assertEqual(paso_de("2023-03-14_19h00-22h00p.tif", datetime(2023, 3, 14)), 8)

    def test_dias_de_pronostico(self):
        self.assertEqual(comun.PASOS_DIA[1], list(range(1, 9)))
        self.assertEqual(comun.PASOS_DIA[3], list(range(17, 25)))

    def test_estado(self):
        self.assertEqual(comun.estado_ciclo(26, 26, 26), "completo")
        self.assertEqual(comun.estado_ciclo(26, 24, 26), "incompleto")
        self.assertEqual(comun.estado_ciclo(0, 0, 0), "sin trihorarios")

    def test_agregado_diario_exige_ocho_pasos(self):
        c = pd.Timestamp("2026-01-01")
        df = pd.DataFrame({"ciclo": c, "paso": range(26), "prec": 1.0, "temp": 20.0, "hr": 80.0})
        d = diario_desde_3h(df)
        self.assertEqual(d.prec.tolist(), [8.0, 8.0, 8.0])
        df.loc[df.paso == 10, "prec"] = np.nan
        self.assertEqual(diario_desde_3h(df).dia.tolist(), [1, 3])


class SensorClavado(unittest.TestCase):
    def serie(self):
        t = pd.date_range("2026-10-01", periods=600, freq="h")
        h = pd.Series(1.0 + 0.3 * np.sin(np.arange(600) / 7.0), index=t)
        h.iloc[100:300] = 1.46
        h.iloc[150] = 1.47
        h.iloc[400:460] = 0.80
        return h

    def test_marca_el_tramo_largo_completo_y_solo_ese(self):
        h = self.serie()
        m = sensor_clavado(h, 120, 0.01)
        self.assertTrue(m.iloc[100:300].all())
        self.assertEqual(int(m.sum()), 200)

    def test_tolera_huecos_dentro_del_tramo(self):
        h = self.serie().drop(self.serie().index[180:200])
        m = sensor_clavado(h, 120, 0.01)
        self.assertEqual(int(m.sum()), 180)

    def test_serie_normal_no_se_marca(self):
        t = pd.date_range("2026-01-01", periods=500, freq="h")
        h = pd.Series(1.0 + 0.3 * np.sin(np.arange(500) / 7.0), index=t)
        self.assertEqual(int(sensor_clavado(h, 120, 0.01).sum()), 0)

    def test_registro_por_tramos(self):
        h = self.serie()
        motivo = pd.Series("", index=h.index)
        motivo[sensor_clavado(h, 120, 0.01)] = "sensor clavado"
        r = registro_calidad(h, motivo)
        self.assertEqual(len(r), 1)
        self.assertEqual(int(r.horas.iloc[0]), 200)
        self.assertEqual(str(r.inicio.iloc[0]), "2026-10-05 04:00:00")


class Metricas(unittest.TestCase):
    def test_pronostico_perfecto(self):
        o = pd.Series(np.linspace(10, 200, 50))
        m = comun.evaluar(o, o)
        self.assertAlmostEqual(m["NSE"], 1); self.assertAlmostEqual(m["KGE"], 1)
        self.assertAlmostEqual(m["RMSE"], 0); self.assertAlmostEqual(m["PBIAS"], 0)

    def test_media_como_pronostico(self):
        o = pd.Series(np.linspace(10, 200, 50))
        self.assertAlmostEqual(comun.nse(o, pd.Series(o.mean(), index=o.index)), 0)

    def test_sesgo(self):
        o = pd.Series(np.linspace(10, 200, 50))
        self.assertAlmostEqual(comun.pbias(o, 1.1 * o), 10)

    def test_curva(self):
        self.assertAlmostEqual(float(comun.caudal(1.0)), 22.8726 * 1.5 ** 2.34927)


if __name__ == "__main__":
    unittest.main()
