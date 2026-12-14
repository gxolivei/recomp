import unittest

from recomp import dates, targets
from recomp.records import add
from tests.helpers import temp_conn

HOJE = "2026-10-27"
P = {"fonte": "informado", "confianca": "alta"}


def meta(conn, desde, kcal=(2200, 2300)):
    return add(conn, "meta", {"vigente_desde": desde, "kcal_min": kcal[0], "kcal_max": kcal[1], "prot_min": 165,
                              "prot_max": 180, "gord_min": 65, "sono_h": 7})


def weights(conn, start_kg, per_day, days=15):
    for i in range(days):
        add(conn, "peso", {"data": dates.shift(HOJE, -i), "kg": round(start_kg - per_day * (days - 1 - i), 2), **P})


class TargetsTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()

    def test_target_history_by_date(self):
        meta(self.conn, "2026-10-01", (2200, 2300))
        meta(self.conn, "2026-10-20", (2350, 2450))
        self.assertEqual(targets.target_for(self.conn, "2026-10-19")["kcal_min"], 2200)
        self.assertEqual(targets.target_for(self.conn, "2026-10-20")["kcal_min"], 2350)
        self.assertIsNone(targets.target_for(self.conn, "2026-09-30"))

    def test_r1_fires_on_fast_loss(self):
        meta(self.conn, "2026-10-01")
        weights(self.conn, 84, 0.15)
        pid = targets.evaluate(self.conn, HOJE)
        p = targets.pending(self.conn)
        self.assertEqual((p["id"], p["regra"], p["kcal_min"], p["kcal_max"]), (pid, "R1_perda_rapida", 2350, 2450))

    def test_r3_fires_when_stalled(self):
        meta(self.conn, "2026-10-01")
        weights(self.conn, 82, 0.0, days=21)  # avg7(hoje-14) needs weigh-ins back to hoje-20
        for d in (-14, -7):  # flat strength: evidence of "sem ganho de força"
            add(self.conn, "treino", {"data": dates.shift(HOJE, d), "nome": "A", **P,
                                      "series": [{"exercicio": "Supino", "reps": 8, "carga_kg": 80}]})
        targets.evaluate(self.conn, HOJE)
        p = targets.pending(self.conn)
        self.assertEqual((p["regra"], p["kcal_min"]), ("R3_estagnado", 2050))

    def test_r3_needs_strength_data(self):
        meta(self.conn, "2026-10-01")
        weights(self.conn, 82, 0.0, days=21)
        self.assertIsNone(targets.evaluate(self.conn, HOJE))

    def test_no_duplicate_pending(self):
        meta(self.conn, "2026-10-01")
        weights(self.conn, 84, 0.15)
        targets.evaluate(self.conn, HOJE)
        self.assertIsNone(targets.evaluate(self.conn, HOJE))

    def test_cooldown_14_days(self):
        meta(self.conn, "2026-10-20")
        weights(self.conn, 84, 0.15)
        self.assertIsNone(targets.evaluate(self.conn, HOJE))

    def test_accept_creates_dated_target(self):
        meta(self.conn, "2026-10-01")
        weights(self.conn, 84, 0.15)
        pid = targets.evaluate(self.conn, HOJE)
        targets.decide(self.conn, pid, True, HOJE)
        self.assertEqual(targets.target_for(self.conn, HOJE)["kcal_min"], 2350)
        self.assertIsNone(targets.pending(self.conn))

    def test_refuse_keeps_target(self):
        meta(self.conn, "2026-10-01")
        weights(self.conn, 84, 0.15)
        pid = targets.evaluate(self.conn, HOJE)
        targets.decide(self.conn, pid, False, HOJE)
        self.assertEqual(targets.target_for(self.conn, HOJE)["kcal_min"], 2200)
        self.assertIsNone(targets.pending(self.conn))

    def test_rules_skip_without_data(self):
        meta(self.conn, "2026-10-01")
        self.assertIsNone(targets.evaluate(self.conn, HOJE))


if __name__ == "__main__":
    unittest.main()
