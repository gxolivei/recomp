import unittest

from recomp import dates, projecao
from recomp.records import add
from tests.helpers import temp_conn

INI = "2026-08-01"
TRUE_T = 2700.0
INTAKE = 2200.0


COMP = projecao.Comp(osseo=12.4, residual=0.241)


def aval(conn, data, peso, gord):
    add(conn, "avaliacao", {"data": data, "peso_kg": peso, "gord_kg": gord, "magra_kg": peso - gord,
                            "ossea_kg": COMP.osseo, "residual_kg": round(COMP.residual * peso, 2),
                            "muscular_kg": round(peso * COMP.c - gord - COMP.osseo, 2),
                            "fonte": "avaliacao", "confianca": "alta"})


def simulate(conn, days, start_fm=16.0, peso=82.0, g=0.0):
    """Assessment on day 0, then logged intake and exact morning weights from the model itself."""
    aval(conn, INI, peso, start_fm)
    add(conn, "meta", {"vigente_desde": INI, "kcal_min": 2200, "kcal_max": 2300, "prot_min": 165, "prot_max": 180,
                       "gord_min": 65, "sono_h": 7})
    x = [start_fm, peso * COMP.c - start_fm - COMP.osseo, TRUE_T, g]
    for i in range(days):
        d = dates.shift(INI, i)
        if i:
            add(conn, "peso", {"data": d, "kg": round(COMP.peso(x), 2), "fonte": "informado", "confianca": "alta"})
        add(conn, "refeicao", {"data": d, "item": "dia", "kcal": INTAKE, "prot_g": 170, "fonte": "estimativa",
                               "confianca": "media"})
        x = projecao._f(x, INTAKE, COMP)
    return dates.shift(INI, days), x


class ProjecaoTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()

    def test_none_without_assessment(self):
        self.assertIsNone(projecao.estimar(self.conn, INI))

    def test_learns_expenditure_from_weight_trend(self):
        hoje, truth = simulate(self.conn, 60)
        r = projecao.estimar(self.conn, hoje)
        self.assertLess(abs(r["estado"]["tdee"] - truth[2]), 200)
        self.assertLess(r["estado"]["tdee_sd"], 300)  # started at ±400
        self.assertAlmostEqual(r["estado"]["peso"], COMP.peso(truth), delta=0.5)

    def test_compartments_come_from_assessments(self):
        aval(self.conn, INI, 80.4, 16.2)
        r = projecao.estimar(self.conn, INI)
        self.assertEqual(r["parametros"], {"osseo_kg": 12.4, "residual_frac": 0.241})
        self.assertAlmostEqual(r["estado"]["mm"], 80.4 * 0.759 - 16.2 - 12.4, places=1)
        self.assertAlmostEqual(r["estado"]["ffm"], 80.4 - 16.2, places=1)

    def test_energy_is_conserved(self):
        for fm in (40.0, 16.0, 6.0):
            x0 = [fm, 33.0, 2700.0, 0.01]
            x = projecao._f(x0, 2200.0, COMP)
            dres = COMP.residual / COMP.c * ((x[0] - x0[0]) + (x[1] - x0[1]))
            energy = (x[0] - x0[0]) * projecao.RHO_FM + ((x[1] - x0[1]) + dres) * projecao.RHO_LEAN
            self.assertAlmostEqual(energy, 2200.0 - 2700.0, places=6)

    def test_deficit_costs_little_muscle_until_lean(self):
        """Forbes: the lean share of a deficit grows as fat falls; with plenty of fat it is zero."""
        fat = projecao._f([40.0, 33.0, 2700.0, 0.0], 2200.0, COMP)
        self.assertEqual(fat[1], 33.0)
        lean = projecao._f([8.0, 33.0, 2700.0, 0.0], 2200.0, COMP)
        self.assertLess(lean[1], 33.0)
        self.assertLess(lean[0], 8.0)

    def test_fat_loss_slows_as_fat_falls(self):
        d16 = 16.0 - projecao._f([16.0, 33.0, 2700.0, 0.0], 2200.0, COMP)[0]
        d6 = 6.0 - projecao._f([6.0, 33.0, 2700.0, 0.0], 2200.0, COMP)[0]
        self.assertLess(d6, d16)

    def test_expenditure_follows_body_mass(self):
        x = projecao._f([16.0, 33.0, 2700.0, 0.0], 2200.0, COMP)
        self.assertLess(x[2], 2700.0)
        x = projecao._f([16.0, 33.0, 2700.0, 0.0], 3200.0, COMP)
        self.assertGreater(x[2], 2700.0)

    def test_long_projection_never_reaches_implausible_fat(self):
        aval(self.conn, INI, 79.0, 12.6)
        add(self.conn, "meta", {"vigente_desde": INI, "kcal_min": 1500, "kcal_max": 1500, "prot_min": 165,
                                "prot_max": 180, "gord_min": 65, "sono_h": 7})
        f = projecao.estimar(self.conn, INI)["futuro"]
        self.assertGreater(f[-1]["bf_pct"], 5.0)
        drops = [f[i]["fm"] - f[i + 1]["fm"] for i in (0, len(f) - 2)]
        self.assertLess(drops[1], drops[0])  # decelerates

    def test_learns_muscle_gain_from_assessments(self):
        aval(self.conn, INI, 82, 16)
        later = dates.shift(INI, 90)
        aval(self.conn, later, 82, 14)  # same weight, 2 kg less fat: muscle up
        e = projecao.estimar(self.conn, later)["estado"]
        self.assertGreater(e["g_kg_mes"], 0)
        self.assertGreater(e["mm"], 82 * COMP.c - 16 - COMP.osseo + 1)

    def test_projection_loses_fat_in_deficit_and_widens(self):
        hoje, _ = simulate(self.conn, 45)
        r = projecao.estimar(self.conn, hoje)
        f = r["futuro"]
        self.assertLessEqual(len(f), projecao.HORIZONTE)
        hit = r["alvos"][-1]["data"]
        if hit:
            self.assertGreaterEqual(f[-1]["data"], dates.shift(hit, projecao.APOS_ALVO))
        self.assertLess(f[-1]["fm"], r["estado"]["fm"])
        self.assertGreater(f[-1]["fm_sd"], f[0]["fm_sd"])
        self.assertEqual([a["bf_pct"] for a in r["alvos"]], list(projecao.ALVOS))

    def test_readiness(self):
        hoje, _ = simulate(self.conn, 30)
        d = projecao.estimar(self.conn, hoje)["dados"]
        self.assertTrue(d["pronto"])
        self.assertFalse(projecao.estimar(self.conn, dates.shift(INI, 5))["dados"]["pronto"])

    def test_assessment_pulls_estimate(self):
        aval(self.conn, INI, 82, 16)
        later = dates.shift(INI, 60)
        aval(self.conn, later, 80, 13)
        r = projecao.estimar(self.conn, later)
        e = r["estado"]
        self.assertAlmostEqual(e["fm"], 13, delta=0.1)  # the assessment is the reference
        self.assertAlmostEqual(e["peso"], 80, delta=0.1)
        mid = next(x for x in r["serie"] if x["data"] == dates.shift(INI, 30))
        self.assertTrue(13.5 < mid["fm"] < 15.5)  # smoothed history sits between the two assessments

if __name__ == "__main__":
    unittest.main()
