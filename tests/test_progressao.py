import unittest

from recomp import progressao
from recomp.records import add
from tests.helpers import temp_conn

D1, D2 = "2026-10-21", "2026-10-28"


def treino(conn, data, ex, sets, nome="T"):
    """sets: (reps, load) or (reps, load, False) for a set that stopped short of failure."""
    add(conn, "treino", {"data": data, "nome": nome, "fonte": "app_academia", "confianca": "alta",
                         "series": [{"exercicio": ex, "ordem": i + 1, "reps": s[0], "carga_kg": s[1],
                                     **({"falha": s[2]} if len(s) > 2 else {})}
                                    for i, s in enumerate(sets)]})


def rec(conn, hoje=D2):
    return {e["exercicio"]: e for e in progressao.recomendar(conn, hoje)["exercicios"]}


class ProgressaoTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        add(self.conn, "exercicio", {"nome": "Rosca", "grupo": "Bíceps", "passo_kg": 2})

    def test_up_one_step_when_target_hit_in_every_set(self):
        treino(self.conn, D2, "Rosca", [(15, 40)] * 3)
        p = rec(self.conn)["Rosca"]["proxima"]
        self.assertEqual((p["acao"], p["carga"], p["reps_alvo"]), ("subir", 42, 15))

    def test_hold_when_a_set_missed_target(self):
        treino(self.conn, D2, "Rosca", [(15, 40), (14, 40), (13, 40)])
        self.assertEqual(rec(self.conn)["Rosca"]["proxima"]["acao"], "manter")

    def test_reduce_below_range(self):
        treino(self.conn, D2, "Rosca", [(15, 40), (9, 40), (9, 40)])
        p = rec(self.conn)["Rosca"]["proxima"]
        self.assertEqual((p["acao"], p["carga"]), ("reduzir", 38))

    def test_drop_only_in_last_set_holds_load(self):
        treino(self.conn, D2, "Rosca", [(15, 40), (15, 40), (9, 40)])  # fatigue after sets to failure, not too heavy
        p = rec(self.conn)["Rosca"]["proxima"]
        self.assertEqual((p["acao"], p["carga"], p["reps_alvo"]), ("manter", 40, 15))

    def test_lone_set_at_top_load_below_range_still_reduces(self):
        add(self.conn, "exercicio", {"nome": "Remada", "grupo": "Costas", "passo_kg": 5})
        treino(self.conn, D1, "Remada", [(15, 25)] * 3)
        treino(self.conn, D2, "Remada", [(12, 25), (17, 20), (17, 20)])  # first set failed, then dropped the load
        p = rec(self.conn)["Remada"]["proxima"]
        self.assertEqual((p["acao"], p["carga"], p["reps_alvo"]), ("reduzir", 20, 17))

    def test_set_stopped_short_of_failure_does_not_lower_the_load(self):
        treino(self.conn, D2, "Rosca", [(10, 40, False), (16, 40), (16, 40), (14, 40), (14, 40), (12, 40)])
        p = rec(self.conn)["Rosca"]["proxima"]
        self.assertEqual((p["acao"], p["carga"], p["reps_alvo"]), ("manter", 40, 16))

    def test_session_without_a_set_to_failure_asks_for_one(self):
        treino(self.conn, D2, "Rosca", [(10, 40, False)] * 3)
        r = rec(self.conn)["Rosca"]
        p = r["proxima"]
        self.assertEqual((p["acao"], p["carga"], p["reps_alvo"]), ("manter", 40, None))
        self.assertIn("falha", p["motivo"])
        self.assertNotIn("e1rm", r)
        self.assertNotIn("previsao_reps", p)

    def test_strength_comes_only_from_sets_to_failure(self):
        treino(self.conn, D1, "Rosca", [(10, 40, False)] * 3)
        treino(self.conn, D2, "Rosca", [(16, 40)] * 3)
        self.assertEqual(rec(self.conn)["Rosca"]["e1rm"], 61.3)

    def test_big_step_adds_reps_first(self):
        add(self.conn, "exercicio", {"nome": "Puxador", "grupo": "Costas", "passo_kg": 7})
        treino(self.conn, D2, "Puxador", [(15, 47), (15, 54), (15, 54)])
        p = rec(self.conn)["Puxador"]["proxima"]
        self.assertEqual((p["acao"], p["carga"], p["reps_alvo"]), ("manter", 54, 17))  # 61 kg → ~10 reps < 11

    def test_bad_sleep_holds_increase(self):
        add(self.conn, "meta", {"vigente_desde": D1, "kcal_min": 2200, "prot_min": 165, "sono_h": 7})
        add(self.conn, "sono", {"data": D2, "minutos": 330, "fonte": "apple_health", "confianca": "alta"})
        treino(self.conn, D2, "Rosca", [(15, 40)] * 3)
        p = rec(self.conn)["Rosca"]["proxima"]
        self.assertEqual((p["acao"], p["carga"]), ("manter", 40))
        self.assertIn("sono", p["motivo"])

    def test_step_from_history_ignores_warmup_ramps(self):
        treino(self.conn, D1, "Leg", [(12, 50), (12, 65)])
        treino(self.conn, D2, "Leg", [(12, 50), (12, 70)])
        r = rec(self.conn)["Leg"]
        self.assertEqual((r["passo_kg"], r["passo_fonte"]), (5, "historico"))

    def test_strength_trend_across_sessions(self):
        treino(self.conn, D1, "Rosca", [(15, 40)] * 3)
        treino(self.conn, D2, "Rosca", [(15, 42)] * 3)
        r = rec(self.conn)["Rosca"]
        self.assertGreater(r["tendencia_pct_sem"], 0)

    def test_reps_target_carries_after_load_increase(self):
        treino(self.conn, D1, "Rosca", [(15, 40)] * 3)
        treino(self.conn, D2, "Rosca", [(12, 42)] * 3)
        p = rec(self.conn)["Rosca"]["proxima"]
        self.assertEqual((p["acao"], p["carga"], p["reps_alvo"]), ("manter", 42, 15))

    def test_below_range_after_increase_goes_back(self):
        treino(self.conn, D1, "Rosca", [(15, 40)] * 3)
        treino(self.conn, D2, "Rosca", [(9, 42)] * 3)
        p = rec(self.conn)["Rosca"]["proxima"]
        self.assertEqual((p["acao"], p["carga"], p["reps_alvo"]), ("reduzir", 40, 15))

    def test_raised_target_is_remembered(self):
        add(self.conn, "exercicio", {"nome": "Puxador", "grupo": "Costas", "passo_kg": 7})
        treino(self.conn, D1, "Puxador", [(15, 54)] * 3)  # 61 kg → ~10 reps < 11: chase 17 reps first
        treino(self.conn, D2, "Puxador", [(16, 54)] * 3)
        p = rec(self.conn)["Puxador"]["proxima"]
        self.assertEqual((p["acao"], p["carga"], p["reps_alvo"]), ("manter", 54, 17))

    def test_jump_above_one_step_is_a_new_prescription(self):
        treino(self.conn, D1, "Rosca", [(15, 40)] * 3)
        treino(self.conn, D2, "Rosca", [(10, 60)] * 3)
        self.assertEqual(rec(self.conn)["Rosca"]["proxima"]["reps_alvo"], 10)

    def test_real_strength_jump_is_believed(self):
        add(self.conn, "exercicio", {"nome": "Abdutora", "grupo": "Glúteos", "passo_kg": 8})
        treino(self.conn, D1, "Abdutora", [(10, 61)] * 8)
        treino(self.conn, D2, "Abdutora", [(10, 82)] * 6)
        r = rec(self.conn)["Abdutora"]
        self.assertAlmostEqual(r["e1rm"], 109.3, delta=0.1)
        self.assertEqual((r["proxima"]["acao"], r["proxima"]["carga"]), ("subir", 90))

    def test_one_big_jump_is_not_the_machine_step(self):
        treino(self.conn, D1, "Leg", [(10, 61)] * 3)
        treino(self.conn, D2, "Leg", [(10, 82)] * 3)
        r = rec(self.conn)["Leg"]
        self.assertEqual((r["passo_kg"], r["passo_fonte"]), (2.5, "padrao"))
        self.assertEqual((r["proxima"]["acao"], r["proxima"]["carga"]), ("subir", 84.5))

    def _panturrilha(self):  # same machine: 3×20 in one workout, 3×12 in another
        treino(self.conn, "2026-10-27", "Panturrilha", [(20, 72.5)] * 3, "Quadríceps")
        treino(self.conn, "2026-11-01", "Panturrilha", [(12, 80), (12, 95), (12, 95)], "Glúteo")

    def test_each_rep_prescription_progresses_on_its_own(self):
        self._panturrilha()
        r = rec(self.conn, "2026-11-02")["Panturrilha"]
        self.assertEqual((r["passo_kg"], r["passo_fonte"]), (2.5, "padrao"))  # 72,5 → 95 is not a machine step
        pres = {p["treino"]: p for p in r["prescricoes"]}
        q, g = pres["Quadríceps"]["proxima"], pres["Glúteo"]["proxima"]
        self.assertEqual((q["acao"], q["carga"], q["reps_alvo"]), ("subir", 75, 20))
        self.assertEqual((g["acao"], g["carga"], g["reps_alvo"]), ("subir", 97.5, 12))
        self.assertEqual(q["previsao_reps"], 18)  # strength from the 20-rep sessions only
        self.assertEqual(r["proxima"], g)  # top level: the prescription trained last
        self.assertEqual(r["sessoes"], 2)
        self.assertEqual(r["evolucao"]["status"], "primeira")  # 95 × 12 is not a "progression" over 72,5 × 20

    def test_returning_to_a_prescription_continues_it(self):
        self._panturrilha()
        treino(self.conn, "2026-11-02", "Panturrilha", [(18, 75)] * 3, "Quadríceps")
        r = rec(self.conn, "2026-11-02")["Panturrilha"]
        self.assertEqual([(p["treino"], p["sessoes"]) for p in r["prescricoes"]], [("Glúteo", 1), ("Quadríceps", 2)])
        self.assertEqual((r["proxima"]["acao"], r["proxima"]["carga"], r["proxima"]["reps_alvo"]), ("manter", 75, 20))
        self.assertEqual((r["evolucao"]["status"], r["evolucao"]["delta_kg"], r["evolucao"]["data_ant"]),
                         ("progressao", 2.5, "2026-10-27"))
        glu = r["prescricoes"][0]["proxima"]
        self.assertEqual((glu["carga"], glu["reps_alvo"]), (97.5, 12))

    def test_same_reps_at_a_higher_load_stay_one_prescription(self):
        treino(self.conn, D1, "Abdutora", [(10, 61)] * 3, "A")
        treino(self.conn, D2, "Abdutora", [(10, 82)] * 3, "B")
        self.assertEqual(len(rec(self.conn)["Abdutora"]["prescricoes"]), 1)

    def test_failing_one_step_up_stays_in_the_prescription(self):
        treino(self.conn, D1, "Rosca", [(15, 40)] * 3)
        treino(self.conn, D2, "Rosca", [(9, 42)] * 3)
        self.assertEqual(len(rec(self.conn)["Rosca"]["prescricoes"]), 1)

    def test_forecast_at_the_recommended_load(self):
        treino(self.conn, D2, "Rosca", [(15, 40)] * 3)
        p = rec(self.conn)["Rosca"]["proxima"]
        self.assertEqual(p["previsao_reps"], 13)  # Epley: 60 kg de 1RM em 42 kg
        self.assertLess(p["previsao_min"], p["previsao_reps"])
        self.assertGreater(p["previsao_max"], p["previsao_reps"])

    def test_scenarios_say_what_each_outcome_leads_to(self):
        treino(self.conn, D2, "Rosca", [(15, 40)] * 3)
        c = rec(self.conn)["Rosca"]["proxima"]["cenarios"]
        self.assertEqual([(x["se"], x["acao"], x["carga"]) for x in c],
                         [("15 reps em todas as séries", "subir", 44),
                          ("11–14 reps", "manter", 42),
                          ("menos de 11 reps", "reduzir", 40)])

    def test_clusters_have_no_scenarios_or_forecast(self):
        add(self.conn, "treino", {"data": D2, "nome": "T", "fonte": "app_academia", "confianca": "alta",
                                  "series": [{"exercicio": "Unilateral", "ordem": 1, "reps_texto": "5*5*5*5", "carga_kg": 20}]})
        p = rec(self.conn)["Unilateral"]["proxima"]
        self.assertEqual(p["cenarios"], [])
        self.assertNotIn("previsao_reps", p)

    def test_no_load_exercise_chases_reps(self):
        treino(self.conn, D2, "Abdominal", [(15, 0)] * 2)
        p = rec(self.conn)["Abdominal"]["proxima"]
        self.assertEqual((p["acao"], p["reps_alvo"]), ("manter", 17))
        self.assertNotIn("cluster", p["motivo"])

    def test_evolution_and_load_record(self):
        treino(self.conn, D1, "Rosca", [(15, 40)] * 3)
        treino(self.conn, D2, "Rosca", [(15, 42)] * 3)
        r = rec(self.conn)["Rosca"]
        self.assertEqual((r["evolucao"]["status"], r["evolucao"]["delta_kg"], r["evolucao"]["data_ant"]),
                         ("progressao", 2, D1))
        self.assertEqual(r["recorde_carga"], {"carga": 42, "data": D2})

    def test_weekly_volume_per_group(self):
        treino(self.conn, D2, "Rosca", [(15, 40)] * 3)
        v = {g["grupo"]: g for g in progressao.volume_semanal(self.conn, D2)}
        self.assertEqual((v["Bíceps"]["series"], v["Bíceps"]["status"]), (3, "baixo"))

    def test_weekly_volume_is_the_average_of_the_last_14_days(self):
        # a 5-workout rotation makes a 7-day count catch some workouts twice: average two weeks instead
        for d in ("2026-10-13", "2026-10-15", "2026-10-22", D2):  # 15 days before D2: outside the window
            treino(self.conn, d, "Rosca", [(15, 40)] * 3)
        v = {g["grupo"]: g for g in progressao.volume_semanal(self.conn, D2)}
        self.assertEqual((v["Bíceps"]["series"], v["Bíceps"]["janela_dias"]), (4.5, 14))

    def test_short_history_averages_only_the_days_logged(self):
        treino(self.conn, "2026-10-19", "Rosca", [(15, 40)] * 3)  # history starts 10 days before D2
        treino(self.conn, D2, "Rosca", [(15, 40)] * 3)
        v = {g["grupo"]: g for g in progressao.volume_semanal(self.conn, D2)}
        self.assertEqual((v["Bíceps"]["series"], v["Bíceps"]["janela_dias"]), (4.2, 10))


class SugerirSerieTest(unittest.TestCase):
    def presc(self, alvo=10, passo=10, e1=191):
        return {"reps_alvo": alvo, "passo_kg": passo, "e1rm": e1}

    def test_set_in_range_holds(self):
        r = progressao.sugerir_serie(self.presc(), 160, 7, True, False)
        self.assertEqual((r["acao"], r["carga"]), ("manter", 160))
        self.assertEqual(r["texto"], "Mantenha 160 kg. 7 reps, dentro da faixa (6–10).")

    def test_set_above_target_steps_up(self):
        r = progressao.sugerir_serie(self.presc(10, 10, 210), 150, 12, True, False)
        self.assertEqual((r["acao"], r["carga"]), ("subir", 160))
        self.assertEqual(r["texto"], "Suba para 160 kg.")

    def test_big_step_chases_reps(self):
        r = progressao.sugerir_serie(self.presc(14, 10, 45), 30, 15, True, False)
        self.assertEqual((r["acao"], r["carga"], r["reps_alvo"]), ("manter", 30, 17))
        self.assertTrue(r["texto"].startswith("Mantenha 30 kg e busque 17 reps"))

    def test_big_step_without_e1rm(self):
        r = progressao.sugerir_serie(self.presc(14, 10, None), 30, 15, True, False)
        self.assertEqual((r["acao"], r["reps_alvo"]), ("manter", 17))

    def test_below_floor_reduces_unless_last(self):
        r = progressao.sugerir_serie(self.presc(), 160, 4, True, False)
        self.assertEqual((r["acao"], r["carga"]), ("reduzir", 150))
        self.assertTrue(r["texto"].startswith("Desça para 150 kg."))
        r = progressao.sugerir_serie(self.presc(), 160, 4, True, True)
        self.assertEqual((r["acao"], r["carga"]), ("manter", 160))
        self.assertTrue(r["texto"].startswith("Mantenha 160 kg"))

    def test_prediction_rounds_before_comparing(self):
        # raw prediction 5.7 reps at 100 kg rounds to 6 = piso: not below it, so step up
        r = progressao.sugerir_serie(self.presc(10, 15, 119), 85, 11, True, False)
        self.assertEqual((r["acao"], r["carga"]), ("subir", 100))

    def test_boundaries(self):
        p = self.presc()
        self.assertEqual(progressao.sugerir_serie(p, 160, 10, True, False)["acao"], "manter")
        self.assertEqual(progressao.sugerir_serie(p, 160, 6, True, False)["acao"], "manter")
        self.assertEqual(progressao.sugerir_serie(p, 160, 5, True, False)["acao"], "reduzir")

    def test_reduce_clamps_at_zero(self):
        r = progressao.sugerir_serie(self.presc(10, 10, 20), 5, 1, True, False)
        self.assertEqual(r["carga"], 0)

    def test_not_to_failure_holds(self):
        r = progressao.sugerir_serie(self.presc(), 160, 12, False, False)
        self.assertEqual((r["acao"], r["carga"]), ("manter", 160))
        self.assertEqual(r["texto"], "Mantenha 160 kg e vá até a falha na próxima.")

    def test_no_target_holds(self):
        r = progressao.sugerir_serie(self.presc(None), 107.5, 9, True, False)
        self.assertEqual((r["acao"], r["reps_alvo"]), ("manter", None))
        self.assertEqual(r["texto"], "Mantenha 107,5 kg e registre até a falha.")

    def test_table_matches_function(self):
        p = self.presc()
        t = progressao.tabela_decisao(p, 160, False)
        self.assertEqual(sorted(t), list(range(1, 31)))
        for reps, v in t.items():
            self.assertEqual(v, progressao.sugerir_serie(p, 160, reps, True, False))


class CalibracaoTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        add(self.conn, "exercicio", {"nome": "Leg", "grupo": "Quadríceps", "passo_kg": 10})

    def test_gap_over_21_days_calibrates(self):
        treino(self.conn, "2026-11-07", "Leg", [(10, 150)] * 3)
        r = rec(self.conn, "2026-12-13")["Leg"]
        for p in (r["proxima"], r["prescricoes"][-1]["proxima"]):
            self.assertEqual((p["acao"], p["carga"], p["calibracao"]), ("manter", 150, True))
            self.assertEqual(p["reps_alvo"], 10)
            self.assertNotIn("previsao_reps", p)
            self.assertEqual(p["cenarios"], [])
            self.assertEqual(p["motivo"], "Mais de 3 semanas sem registro: repita 150 kg até a falha para recalibrar.")

    def test_gap_of_21_days_is_normal(self):
        treino(self.conn, "2026-11-07", "Leg", [(10, 150)] * 3)
        p = rec(self.conn, "2026-11-28")["Leg"]["proxima"]
        self.assertFalse(p["calibracao"])
        self.assertEqual(p["acao"], "subir")

    def test_trend_crosses_an_unlogged_gap(self):
        # weeks without records are training that went unlogged, not a layoff: the trend keeps its history
        for d, kg in (("2026-09-01", 100), ("2026-09-08", 110), ("2026-09-15", 120)):
            treino(self.conn, d, "Leg", [(10, kg)] * 3)
        treino(self.conn, "2026-11-01", "Leg", [(10, 120)] * 3)
        t = rec(self.conn, "2026-11-02")["Leg"]["tendencia_pct_sem"]
        self.assertIsNotNone(t)
        self.assertGreater(t, 0)


if __name__ == "__main__":
    unittest.main()
