import unittest

from recomp.records import add
from recomp.records import ValidationError
from recomp.training import comparar_sessoes, e1rm, exercise_log, proximo_treino, set_volume, strength, ungrouped, volume_by_day
from tests.helpers import temp_conn

D = "2026-10-27"

QUADRICEPS = [  # a leg day
    ("Cadeira extensora", [(10, 61)] * 3),
    ("Cadeira adutora", [(10, 95)] * 6),
    ("Agachamento hack", [(12, 30)] * 3),
    ("Leg press 45°", [(12, 50), (12, 65), (12, 65)]),
    ("Panturrilha sentada", [(20, 70)] * 3),
]


def add_quadriceps(conn, data=D):
    series = []
    for ex, sets in QUADRICEPS:
        series += [{"exercicio": ex, "ordem": i + 1, "reps": r, "carga_kg": c} for i, (r, c) in enumerate(sets)]
    series += [{"exercicio": "Extensora unilateral", "ordem": i + 1, "reps_texto": "5*5*5*5",
                "carga_kg": 20} for i in range(2)]
    return add(conn, "treino", {"data": data, "nome": "Quadríceps", "fonte": "app_academia", "confianca": "alta",
                                "series": series})


class TrainingTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()

    def test_next_workout_after_long_gap(self):
        self.assertIsNone(proximo_treino(self.conn, "2026-12-13"))
        for dia, nome in enumerate("ABCDE", 8):
            add(self.conn, "treino", {"data": f"2026-11-{dia:02d}", "nome": nome, "fonte": "app_academia",
                                      "confianca": "alta", "series": [
                {"exercicio": "Cadeira extensora", "ordem": 1, "reps": 10, "carga_kg": 60}]})
        self.assertEqual(proximo_treino(self.conn, "2026-12-13"), "A")

    def _treino(self, data, nome, com_series=True):
        add(self.conn, "treino", {"data": data, "nome": nome, "fonte": "app_academia", "confianca": "alta",
                                  **({"series": [{"exercicio": "Cadeira extensora", "ordem": 1, "reps": 10,
                                                  "carga_kg": 60}]} if com_series else {})})

    def test_rotation_continues_after_gap_and_one_workout(self):
        for dia, nome in [("11-07", "Quadríceps"), ("11-08", "Costas"), ("11-10", "Flexora"), ("11-11", "Supino"),
                          ("11-12", "Glúteo"), ("12-14", "Glúteo")]:
            self._treino(f"2026-{dia}", nome)
        self.assertEqual(proximo_treino(self.conn, "2026-12-15"), "Quadríceps")

    def test_cardio_without_sets_ignored(self):
        for dia, nome in [("12-01", "A"), ("12-02", "B")]:
            self._treino(f"2026-{dia}", nome)
        self._treino("2026-12-03", "A", com_series=False)
        self.assertEqual(proximo_treino(self.conn, "2026-12-10"), "A")

    def test_epley(self):
        self.assertAlmostEqual(e1rm(65, 12), 91.0)
        self.assertIsNone(e1rm(0, 10))
        self.assertIsNone(e1rm(50, None))

    def test_cluster_set_volume(self):
        self.assertEqual(set_volume({"reps": None, "reps_texto": "5*5*5*5", "carga_kg": 20}), 400)

    def test_volume_matches_diary(self):
        add_quadriceps(self.conn)
        self.assertEqual(volume_by_day(self.conn, D, D), {D: 15770.0})

    def test_best_set_per_session(self):
        add_quadriceps(self.conn)
        lp = next(s for s in strength(self.conn, D, D) if s["exercicio"] == "Leg press 45°")
        self.assertEqual((lp["ultima"]["carga"], lp["ultima"]["e1rm"]), (65, 91.0))

    def test_cluster_excluded_from_strength(self):
        add_quadriceps(self.conn)
        names = [s["exercicio"] for s in strength(self.conn, D, D)]
        self.assertNotIn("Extensora unilateral", names)

    def test_delta_none_with_one_session(self):
        add_quadriceps(self.conn)
        self.assertTrue(all(s["delta_pct"] is None for s in strength(self.conn, D, D)))

    def test_delta_and_record_across_sessions(self):
        add(self.conn, "treino", {"data": "2026-10-20", "nome": "A", "fonte": "informado", "confianca": "alta",
                                  "series": [{"exercicio": "Supino", "reps": 8, "carga_kg": 80}]})
        add(self.conn, "treino", {"data": "2026-10-27", "nome": "A", "fonte": "informado", "confianca": "alta",
                                  "series": [{"exercicio": "Supino", "reps": 8, "carga_kg": 84}]})
        s = strength(self.conn, "2026-10-01", "2026-10-27")[0]
        self.assertAlmostEqual(s["delta_pct"], 5.0)
        self.assertEqual(s["recorde"]["data"], "2026-10-27")


    def test_log_groups_every_exercise_including_clusters(self):
        add_quadriceps(self.conn)
        add(self.conn, "exercicio", {"nome": "Cadeira extensora", "grupo": "Quadríceps"})
        add(self.conn, "exercicio", {"nome": "Extensora unilateral", "grupo": "Quadríceps"})
        log = exercise_log(self.conn, D, D)
        self.assertEqual([g["grupo"] for g in log], ["Quadríceps", "Sem grupo"])
        quad = {e["exercicio"]: e for e in log[0]["exercicios"]}
        cluster = quad["Extensora unilateral"]
        self.assertEqual(cluster["sessoes"], [])
        self.assertEqual(cluster["treinos"][0]["volume_kg"], 800)
        self.assertEqual(len(cluster["treinos"][0]["series"]), 2)
        self.assertEqual(quad["Cadeira extensora"]["ultima"]["e1rm"], e1rm(61, 10))
        self.assertEqual(sum(len(g["exercicios"]) for g in log), 6)

    def test_compare_sessions_load_first_then_reps(self):
        s = lambda *sets: [{"carga_kg": c, "reps": r, "reps_texto": None} for r, c in sets]
        cases = [
            (s((10, 82)), s((10, 61)), "progressao", 21, 0),
            (s((10, 50)), s((12, 55)), "reducao", -5, -2),
            (s((12, 40), (12, 40)), s((12, 40), (10, 40)), "progressao", 0, 1),
            (s((10, 40)), s((12, 40)), "reducao", 0, -2),
            (s((12, 40)), s((12, 40)), "manteve", 0, 0),
            (s((15, 0)), s((12, 0)), "progressao", 0, 3),
        ]
        for cur, ant, status, dkg, dreps in cases:
            c = comparar_sessoes(cur, ant)
            self.assertEqual((c["status"], c["delta_kg"], c["delta_reps"]), (status, dkg, dreps))

    def test_compare_ignores_sets_stopped_short_of_failure(self):
        s = lambda *sets: [{"carga_kg": c, "reps": r, "reps_texto": None, "falha": f} for r, c, f in sets]
        c = comparar_sessoes(s((10, 40, 0), (16, 40, 1), (16, 40, 1)), s((16, 40, 1), (16, 40, 1)))
        self.assertEqual((c["status"], c["reps"]), ("manteve", 16))
        c = comparar_sessoes(s((10, 40, 0), (10, 40, 0)), None)  # nothing to failure: what was done
        self.assertEqual(c["reps"], 10)

    def test_strength_trend_skips_sessions_without_a_set_to_failure(self):
        for d, falha in (("2026-10-27", False), ("2026-11-02", True)):
            add(self.conn, "treino", {"data": d, "nome": "Q", "fonte": "app_academia", "confianca": "alta",
                                      "series": [{"exercicio": "Adutora", "ordem": 1, "reps": 10 if not falha else 16,
                                                  "carga_kg": 110, "falha": falha}]})
        t = {x["exercicio"]: x for x in strength(self.conn, "2026-10-01", "2026-11-30")}["Adutora"]
        self.assertEqual([x["data"] for x in t["sessoes"]], ["2026-11-02"])

    def test_compare_uses_only_sets_at_the_top_load(self):
        cur = [{"carga_kg": 50, "reps": 12, "reps_texto": None}, {"carga_kg": 65, "reps": 12, "reps_texto": None}]
        c = comparar_sessoes(cur, None)
        self.assertEqual((c["status"], c["carga"], c["reps"]), ("primeira", 65, 12))

    def test_log_compares_with_the_session_before_the_period(self):
        add(self.conn, "treino", {"data": "2026-10-20", "nome": "A", "fonte": "informado", "confianca": "alta",
                                  "series": [{"exercicio": "Supino", "reps": 8, "carga_kg": 80}]})
        add(self.conn, "treino", {"data": "2026-10-27", "nome": "A", "fonte": "informado", "confianca": "alta",
                                  "series": [{"exercicio": "Supino", "reps": 8, "carga_kg": 84}]})
        log = exercise_log(self.conn, "2026-10-25", "2026-10-27")
        t = log[0]["exercicios"][0]["treinos"]
        self.assertEqual([x["data"] for x in t], ["2026-10-27"])
        self.assertEqual((t[0]["evolucao"]["status"], t[0]["evolucao"]["delta_kg"]), ("progressao", 4))

    def _duas_prescricoes(self):  # same machine: 20 reps in one workout, 12 in the other
        for data, reps, carga in (("2026-10-20", 20, 70), ("2026-10-25", 12, 95), ("2026-10-27", 18, 72.5)):
            add(self.conn, "treino", {"data": data, "nome": "A", "fonte": "informado", "confianca": "alta",
                                      "series": [{"exercicio": "Panturrilha", "reps": reps, "carga_kg": carga}]})

    def test_log_compares_within_the_rep_prescription(self):
        self._duas_prescricoes()
        t = exercise_log(self.conn, "2026-10-20", "2026-10-27")[0]["exercicios"][0]["treinos"]
        self.assertEqual([x["evolucao"]["status"] for x in t], ["primeira", "primeira", "progressao"])
        self.assertEqual(t[2]["evolucao"]["carga_ant"], 70)

    def test_strength_trend_stays_within_the_rep_prescription(self):
        self._duas_prescricoes()
        s = strength(self.conn, "2026-10-20", "2026-10-27")[0]
        self.assertEqual([x["data"] for x in s["comparaveis"]], ["2026-10-20", "2026-10-27"])
        self.assertEqual(s["delta_pct"], round((e1rm(72.5, 18) - e1rm(70, 20)) / e1rm(70, 20) * 100, 1))

    def test_ungrouped_lists_missing_catalog_entries(self):
        add_quadriceps(self.conn)
        add(self.conn, "exercicio", {"nome": "Cadeira adutora", "grupo": "Adutores"})
        self.assertNotIn("Cadeira adutora", ungrouped(self.conn, D, D))
        self.assertIn("Leg press 45°", ungrouped(self.conn, D, D))

    def test_group_must_be_known(self):
        with self.assertRaises(ValidationError):
            add(self.conn, "exercicio", {"nome": "Supino", "grupo": "Braço"})


if __name__ == "__main__":
    unittest.main()
