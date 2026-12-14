import unittest

from recomp import analytics, dates
from recomp.records import add
from tests.helpers import temp_conn

HOJE = "2026-10-27"
SEG = "2026-10-26"  # a Monday: the 7 days before it are one closed week
P = {"fonte": "informado", "confianca": "alta"}


def day(conn, d, kg=None, prot=None, kcal=2200, sono_min=None):
    if kg is not None:
        add(conn, "peso", {"data": d, "kg": kg, **P})
    if prot is not None:
        add(conn, "refeicao", {"data": d, "item": "dia", "kcal": kcal, "prot_g": prot, **P})
    if sono_min is not None:
        add(conn, "sono", {"data": d, "minutos": sono_min, **P})


def lift(conn, d, ex, carga, reps=8):
    add(conn, "treino", {"data": d, "nome": "T", **P, "series": [{"exercicio": ex, "reps": reps, "carga_kg": carga}]})


class AnalyticsTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        add(self.conn, "meta", {"vigente_desde": "2026-09-01", "kcal_min": 2200, "kcal_max": 2300,
                                "prot_min": 165, "prot_max": 180, "gord_min": 65, "sono_h": 7})

    def test_empty_db_verdict_collecting(self):
        v = analytics.verdict(self.conn, HOJE)
        self.assertEqual(v["titulo"], "Coletando dados")
        self.assertIn("7", v["detalhe"])

    def test_closed_week_with_no_data_is_sem_dados(self):
        w = analytics.last_closed_week(self.conn, HOJE)
        self.assertEqual(w["leitura"], {"nivel": "sem_dados", "texto": "Dados insuficientes"})
        self.assertIsNone(w["peso_medio"])

    def test_last_closed_week_is_the_previous_calendar_week(self):
        for hoje in ("2026-11-02", "2026-11-05", "2026-11-08"):  # Monday, Thursday, Sunday
            w = analytics.last_closed_week(self.conn, hoje)
            self.assertEqual((w["ini"], w["fim"], w["em_andamento"]), ("2026-10-26", "2026-11-01", False))

    def test_weeks_run_monday_to_sunday_from_the_current_one(self):
        day(self.conn, "2026-10-27", prot=170)
        for hoje in ("2026-11-02", "2026-11-04", "2026-11-08"):
            w = analytics.weekly(self.conn, hoje, 2)
            self.assertEqual([(x["ini"], x["fim"], x["em_andamento"]) for x in w],
                             [("2026-11-02", "2026-11-08", True), ("2026-10-26", "2026-11-01", False)])
        self.assertEqual(analytics.weekly(self.conn, "2026-11-09", 1)[0]["ini"], "2026-11-09")

    def test_weeks_start_when_tracking_began(self):
        add(self.conn, "sono", {"data": "2026-10-05", "minutos": 400, **P})  # Apple Health history
        add(self.conn, "treino", {"data": "2026-10-06", "nome": "Corrida", **P})
        add(self.conn, "avaliacao", {"data": "2026-05-13", "peso_kg": 84, "fonte": "avaliacao", "confianca": "alta"})
        self.assertEqual(analytics.weekly(self.conn, "2026-11-02", 13), [])  # nothing reported yet
        day(self.conn, "2026-10-28", kg=81)  # mid-week: that whole week is shown, none before it
        self.assertEqual([x["ini"] for x in analytics.weekly(self.conn, "2026-11-02", 13)], ["2026-11-02", "2026-10-26"])
        day(self.conn, "2026-10-25", prot=170)
        self.assertEqual(len(analytics.weekly(self.conn, "2026-11-02", 13)), 3)

    def test_routine_alone_does_not_start_tracking(self):
        whey = add(self.conn, "produto", {"nome": "Whey", "kcal": 108, "prot_g": 27, **P})
        add(self.conn, "rotina", {"nome": "Shake", "produto_id": whey, "dias": "diario", "inicio": "2026-10-01"})
        analytics.last_closed_week(self.conn, "2026-11-02")  # materializes routine meals
        self.assertEqual(analytics.weekly(self.conn, "2026-11-02", 4), [])

    def test_open_week_food_counts_only_closed_days(self):
        day(self.conn, "2026-11-02", prot=170, kcal=2000)
        day(self.conn, "2026-11-03", prot=170, kcal=2200)
        day(self.conn, "2026-11-04", prot=20, kcal=300)  # today, still in progress
        w = analytics.weekly(self.conn, "2026-11-04", 1)[0]
        self.assertEqual((w["kcal"], w["dias_com_comida"]), (2100, 2))

    def test_open_week_on_monday_has_no_food_yet(self):
        day(self.conn, "2026-11-02", kg=80.35, prot=20, kcal=300, sono_min=420)
        lift(self.conn, "2026-11-02", "Agachamento", 100)
        w = analytics.weekly(self.conn, "2026-11-02", 1)[0]
        self.assertEqual((w["kcal"], w["prot_gkg"], w["dias_com_comida"]), (None, None, 0))
        self.assertEqual((w["peso_medio"], w["sono_h"], w["treinos"]), (80.35, 7, 1))
        self.assertEqual(w["volume_t"], 0.8)
        self.assertEqual(w["leitura"], {"nivel": "sem_dados", "texto": "Poucos dias ainda"})

    def test_open_week_gets_a_reading_after_four_closed_days(self):
        for d in ("2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"):
            day(self.conn, d, kg=81, prot=170)
        self.assertEqual(analytics.weekly(self.conn, "2026-11-05", 1)[0]["leitura"]["texto"], "Poucos dias ainda")
        self.assertEqual(analytics.weekly(self.conn, "2026-11-06", 1)[0]["leitura"]["nivel"], "bom")

    def test_open_week_delta_waits_for_three_weighins(self):
        for d in ("2026-10-27", "2026-10-28", "2026-10-29"):
            day(self.conn, d, kg=81)
        day(self.conn, "2026-11-02", kg=82)
        day(self.conn, "2026-11-03", kg=82)
        self.assertIsNone(analytics.weekly(self.conn, "2026-11-03", 1)[0]["delta"])
        day(self.conn, "2026-11-04", kg=82)
        self.assertEqual(analytics.weekly(self.conn, "2026-11-04", 1)[0]["delta"], 1)

    def test_open_week_ignores_what_came_after_the_reference_date(self):
        day(self.conn, "2026-11-02", kg=81, sono_min=420)
        day(self.conn, "2026-11-03", prot=170)
        day(self.conn, "2026-11-04", kg=90, prot=170, sono_min=300)
        lift(self.conn, "2026-11-04", "Agachamento", 100)
        w = analytics.weekly(self.conn, "2026-11-03", 1)[0]
        self.assertEqual((w["peso_medio"], w["sono_h"], w["treinos"], w["volume_t"], w["dias_com_comida"]), (81, 7, 0, 0, 0))

    def test_week_reading_protein_low(self):
        for i in range(1, 8):
            day(self.conn, dates.shift(SEG, -i), kg=82, prot=130, sono_min=450)
        w = analytics.last_closed_week(self.conn, SEG)
        self.assertAlmostEqual(w["prot_gkg"], 1.59, places=2)
        self.assertEqual(w["leitura"], {"nivel": "atencao", "texto": "Subir proteína"})

    def test_week_ignores_missing_days(self):
        for i in (1, 2, 3, 4):
            day(self.conn, dates.shift(SEG, -i), kg=82, prot=170, kcal=2000)
        w = analytics.last_closed_week(self.conn, SEG)
        self.assertEqual((w["kcal"], w["peso_medio"]), (2000, 82))
        self.assertIsNone(w["sono_h"])
        self.assertEqual(w["leitura"]["nivel"], "bom")

    def test_verdict_losing_fat(self):
        for i in range(1, 15):
            day(self.conn, dates.shift(HOJE, -i), kg=round(81 + 0.05 * i, 2), prot=170, sono_min=440)
        for i, d in enumerate([-20, -13, -6]):
            lift(self.conn, dates.shift(HOJE, d), "Agachamento", 100 + 5 * i)
            lift(self.conn, dates.shift(HOJE, d), "Supino", 80 + 2 * i)
        v = analytics.verdict(self.conn, HOJE)
        self.assertEqual(v["titulo"], "Peso caindo, força subindo.")
        self.assertNotIn("noites", v["detalhe"])

    def losing_weight(self, **kw):
        for i in range(1, 15):
            day(self.conn, dates.shift(HOJE, -i), kg=round(81 + 0.05 * i, 2), prot=170, **kw)

    def chip(self, palavra):
        return next(c for c in analytics.verdict(self.conn, HOJE)["chips"] if palavra in c["texto"])

    def test_two_sessions_compare_the_last_with_the_first(self):
        self.losing_weight()
        lift(self.conn, dates.shift(HOJE, -13), "Abdutora", 61, reps=10)
        lift(self.conn, dates.shift(HOJE, -6), "Abdutora", 82, reps=10)
        v = analytics.verdict(self.conn, HOJE)
        self.assertEqual(v["titulo"], "Peso caindo, força subindo.")
        self.assertEqual(self.chip("Força")["texto"], "Força 1/1 (2 sessões cada)")
        self.assertEqual(self.chip("Força")["nivel"], "bom")

    def test_a_workout_logged_today_counts_for_strength(self):
        self.losing_weight()
        lift(self.conn, dates.shift(HOJE, -6), "Flexora", 47, reps=15)
        lift(self.conn, HOJE, "Flexora", 49.5, reps=15)
        self.assertEqual(self.chip("Força")["texto"], "Força 1/1 (2 sessões cada)")

    def test_a_clear_majority_up_is_strength_going_up(self):
        self.losing_weight()
        for i in range(7):
            lift(self.conn, dates.shift(HOJE, -13), f"Sobe{i}", 60)
            lift(self.conn, dates.shift(HOJE, -6), f"Sobe{i}", 80)
        for ex, a, b in (("Igual", 42, 42), ("Cai", 50, 40)):
            lift(self.conn, dates.shift(HOJE, -13), ex, a)
            lift(self.conn, dates.shift(HOJE, -6), ex, b)
        self.assertEqual(analytics.verdict(self.conn, HOJE)["titulo"], "Peso caindo, força subindo.")
        self.assertEqual(self.chip("Força")["nivel"], "bom")

    def test_verdict_detail_is_short_and_names_no_exercises(self):
        self.losing_weight()
        for ex, a, b in (("Sobe", 60, 80), ("Sobe2", 60, 80), ("Cai", 50, 40), ("Cai2", 50, 40)):
            lift(self.conn, dates.shift(HOJE, -13), ex, a)
            lift(self.conn, dates.shift(HOJE, -6), ex, b)
        v = analytics.verdict(self.conn, HOJE)
        self.assertEqual(v["titulo"], "Peso caindo, força oscilando.")
        self.assertIn("kg na média; força em alta em 2 de 4 exercícios.", v["detalhe"])
        self.assertEqual(self.chip("Força")["detalhe"], "Sem alta: cai, cai2")

    def test_verdict_detail_flags_protein_only_below_target(self):
        for i in range(1, 15):
            day(self.conn, dates.shift(HOJE, -i), kg=81, prot=120)
        self.assertIn("Proteína média de 120 g, abaixo da meta de 165 g.", analytics.verdict(self.conn, HOJE)["detalhe"])

    def test_sleep_chip_without_recent_data_is_not_good_or_critical(self):
        self.losing_weight()
        add(self.conn, "sono", {"data": dates.shift(HOJE, -10), "minutos": 300, **P})
        self.assertEqual(self.chip("Sono"), {"nivel": "sem_dados", "texto": "Sono sem dados"})

    def test_one_short_night_is_a_warning_in_the_singular(self):
        self.losing_weight(sono_min=440)
        add(self.conn, "sono", {"data": HOJE, "minutos": 440, **P})
        self.conn.execute("UPDATE sono SET minutos=300 WHERE data=?", (dates.shift(HOJE, -2),))
        self.assertEqual(self.chip("noite"), {"nivel": "atencao", "texto": "1 noite < 6 h"})

    def test_repeated_short_nights_are_critical(self):
        self.losing_weight(sono_min=300)
        c = self.chip("noites")
        self.assertEqual(c["nivel"], "critico")
        self.assertEqual(c["texto"], "14 noites < 6 h")

    def test_verdict_needs_weighins_in_both_halves(self):
        # weigh-ins only in the last 7 days: no comparison possible, so no weight claim
        for i in range(1, 8):
            day(self.conn, dates.shift(HOJE, -i), kg=82 - 0.2 * (7 - i), prot=170)
        for i in range(8, 15):
            day(self.conn, dates.shift(HOJE, -i), prot=170)
        v = analytics.verdict(self.conn, HOJE)
        self.assertEqual(v["titulo"], "Coletando dados")
        self.assertNotIn("+0,0", v["detalhe"])

    def test_verdict_counts_assessment_and_this_morning(self):
        add(self.conn, "avaliacao", {"data": dates.shift(HOJE, -1), "peso_kg": 80.4, "fonte": "avaliacao", "confianca": "alta"})
        day(self.conn, HOJE, kg=80.1)
        v = analytics.verdict(self.conn, HOJE)
        self.assertIn("Faltam 5 pesagens", v["detalhe"])

    def test_verdict_missing_weighins_in_one_half(self):
        for i in range(7, 14):
            day(self.conn, dates.shift(HOJE, -i), kg=82, prot=170)
        self.assertIn("Faltam 2 pesagens", analytics.verdict(self.conn, HOJE)["detalhe"])

    def test_routine_only_days_are_not_food_days(self):
        whey = add(self.conn, "produto", {"nome": "Whey", "kcal": 108, "prot_g": 27, **P})
        add(self.conn, "rotina", {"nome": "Shake", "produto_id": whey, "dias": "diario", "inicio": "2026-10-01"})
        w = analytics.last_closed_week(self.conn, HOJE)
        self.assertEqual((w["dias_com_comida"], w["kcal"], w["prot_gkg"]), (0, None, None))
        self.assertEqual(w["leitura"]["nivel"], "sem_dados")

    def test_strength_moves_ignore_another_rep_prescription(self):
        lift(self.conn, "2026-10-13", "Panturrilha", 70, reps=20)  # e1RM 116,7
        lift(self.conn, "2026-10-14", "Panturrilha", 95, reps=12)  # e1RM 133: other workout, other reps
        lift(self.conn, "2026-10-22", "Panturrilha", 72.5, reps=20)  # e1RM 120,8: up, though below the 12-rep estimate
        self.assertEqual(analytics._strength_moves(self.conn, "2026-10-20", "2026-10-26"), (1, 1))


if __name__ == "__main__":
    unittest.main()
