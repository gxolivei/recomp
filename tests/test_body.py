import unittest

from recomp import body
from recomp.records import add
from tests.helpers import temp_conn

P = {"fonte": "informado", "confianca": "alta"}


class BodyTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()

    def weigh(self, d, kg):
        add(self.conn, "peso", {"data": d, "kg": kg, **P})

    def test_weighins_include_assessments_morning_wins(self):
        add(self.conn, "avaliacao", {"data": "2026-10-26", "peso_kg": 80.4, "fonte": "avaliacao", "confianca": "alta"})
        add(self.conn, "avaliacao", {"data": "2026-10-27", "peso_kg": 82.4, "fonte": "avaliacao", "confianca": "alta"})
        self.weigh("2026-10-27", 82.0)
        self.assertEqual(body.weighins(self.conn, "2026-10-20", "2026-10-27"), {"2026-10-26": 80.4, "2026-10-27": 82.0})

    def test_avg7_needs_three_points(self):
        self.weigh("2026-10-25", 82.0)
        self.weigh("2026-10-27", 81.0)
        self.assertIsNone(body.avg7(self.conn, "2026-10-27"))
        self.weigh("2026-10-21", 82.5)
        self.assertAlmostEqual(body.avg7(self.conn, "2026-10-27"), 81.833, places=2)

    def test_avg7_window_excludes_older(self):
        for d, kg in [("2026-10-20", 90), ("2026-10-21", 82), ("2026-10-22", 82), ("2026-10-27", 82)]:
            self.weigh(d, kg)
        self.assertEqual(body.avg7(self.conn, "2026-10-27"), 82)

    def test_series_has_gaps_as_none(self):
        self.weigh("2026-10-26", 82.0)
        s = body.weight_series(self.conn, "2026-10-25", "2026-10-27")
        self.assertEqual([x["kg"] for x in s], [None, 82.0, None])
        self.assertEqual(len(s), 3)

    def test_ref_weight_falls_back_to_assessment(self):
        add(self.conn, "avaliacao", {"data": "2026-10-27", "peso_kg": 80.4, "fonte": "avaliacao", "confianca": "alta"})
        self.assertEqual(body.ref_weight(self.conn, "2026-10-28"), 80.4)
        self.assertIsNone(body.ref_weight(self.conn, "2026-10-26"))

    def test_sleep_keyed_by_morning(self):
        add(self.conn, "sono", {"data": "2026-10-27", "minutos": 399, "nota_qualidade": 92,
                                "fonte": "apple_health", "confianca": "alta"})
        s = body.sleep_series(self.conn, "2026-10-26", "2026-10-27")
        self.assertEqual(s[0]["horas"], None)
        self.assertEqual((s[1]["horas"], s[1]["nota"]), (6.65, 92))

    def test_prot_per_kg(self):
        self.weigh("2026-10-27", 82.0)
        add(self.conn, "refeicao", {"data": "2026-10-27", "item": "x", "kcal": 400, "prot_g": 164,
                                    "fonte": "estimativa", "confianca": "media"})
        self.assertEqual(body.prot_per_kg(self.conn, "2026-10-27"), 2.0)
        self.assertIsNone(body.prot_per_kg(self.conn, "2026-10-26"))


if __name__ == "__main__":
    unittest.main()
