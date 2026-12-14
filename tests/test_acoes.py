import unittest

from recomp import acoes, dates
from recomp.records import add
from tests.helpers import temp_conn

D = "2026-11-04"
P = {"fonte": "informado", "confianca": "alta"}


class AcoesTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        add(self.conn, "meta", {"vigente_desde": "2026-09-01", "kcal_min": 2200, "kcal_max": 2300,
                                "prot_min": 165, "prot_max": 180, "gord_min": 65, "sono_h": 7})

    def prod(self, nome, n=None, **kw):
        pid = add(self.conn, "produto", {"nome": nome, "kcal": 100, "prot_g": 20, "carb_g": 1, "gord_g": 1,
                                         "fonte": "rotulo", "confianca": "alta", **kw})
        if n is not None:
            add(self.conn, "estoque", {"data": dates.shift(D, -1), "produto_id": pid, "tipo": "contagem", "porcoes": n, **P})
        return pid

    def marmitas(self, n=20):
        return self.prod("Marmitas X — frango com amêndoas, lentilha e legumes (brócolis)", n, papel="refeicao",
                         kcal=344, prot_g=49)

    def registros_em_dia(self):
        add(self.conn, "peso", {"data": D, "kg": 80, **P})
        add(self.conn, "sono", {"data": D, "minutos": 420, **P})

    def comer(self, refeicao=None, kcal=500, prot=40):
        add(self.conn, "refeicao", {"data": D, "item": "x", "kcal": kcal, "prot_g": prot, "gord_g": 70,
                                    **({"refeicao": refeicao} if refeicao else {}), **P})

    def por_tipo(self, tipo):
        return [a for a in acoes.gerar(self.conn, D) if a["tipo"] == tipo]

    def test_next_meal_names_the_marmita_and_what_is_missing(self):
        self.marmitas()
        self.comer("cafe", kcal=923, prot=67)
        a = self.por_tipo("meta")[0]
        self.assertEqual(a["titulo"], "Almoce a marmita de frango com amêndoas, lentilha e legumes")
        self.assertEqual(a["motivo"], "Faltam ~98 g de proteína e ~1.277 kcal hoje")

    def test_after_lunch_the_next_meal_is_dinner(self):
        self.marmitas()
        self.comer("almoco")
        self.assertTrue(self.por_tipo("meta")[0]["titulo"].startswith("Jante a marmita"))

    def test_both_meals_logged_and_still_short_points_to_a_complement(self):
        self.prod("Atum em pedaços natural", 5, papel="lanche", porcao_desc="1 lata", max_dia=1)
        self.comer("almoco")
        self.comer("jantar")
        a = self.por_tipo("meta")[0]
        self.assertEqual(a["titulo"], "Complete com atum em pedaços natural")
        self.assertIn("1 × 1 lata", a["motivo"])

    def test_nothing_at_home_to_close_the_day(self):
        self.prod("Atum em pedaços natural", 0, papel="lanche")
        self.assertEqual(self.por_tipo("meta")[0]["titulo"], "Compre comida para fechar o dia")

    def test_small_gap_with_food_at_home_never_says_buy_food(self):
        azeite = self.prod("Azeite", 30, papel="gordura", kcal=117, prot_g=0, gord_g=13)
        self.comer("almoco", kcal=1000, prot=90)
        self.comer("jantar", kcal=1052, prot=90.5)
        add(self.conn, "refeicao", {"data": D, "refeicao": "lanche", "item": "Azeite", "produto_id": azeite, "porcoes": 1, **P})
        self.assertEqual(self.por_tipo("meta"), [])

    def test_day_on_target_has_no_meal_action(self):
        self.marmitas()
        self.comer(kcal=2250, prot=170)
        self.assertEqual(self.por_tipo("meta"), [])

    def test_dose_of_the_day_clears_once_applied(self):
        pid = add(self.conn, "protocolo", {"nome": "Melatonina", "intervalo_dias": 7, "inicio": "2026-04-01",
                                           "fonte": "prescricao", "confianca": "alta"})
        add(self.conn, "dose", {"protocolo_id": pid, "data": dates.shift(D, -7), **P})
        a = self.por_tipo("dose")[0]
        self.assertEqual((a["titulo"], a["motivo"]), ("Aplique a dose de melatonina", "Prevista para hoje"))
        add(self.conn, "dose", {"protocolo_id": pid, "data": D, **P})
        self.assertEqual(self.por_tipo("dose"), [])

    def test_overdue_dose_says_since_when_and_future_dose_is_silent(self):
        pid = add(self.conn, "protocolo", {"nome": "Melatonina", "intervalo_dias": 7, "inicio": "2026-04-01",
                                           "fonte": "prescricao", "confianca": "alta"})
        add(self.conn, "dose", {"protocolo_id": pid, "data": dates.shift(D, -9), **P})
        self.assertEqual(self.por_tipo("dose")[0]["motivo"], "Atrasada desde 02/11")
        add(self.conn, "dose", {"protocolo_id": pid, "data": dates.shift(D, -1), **P})
        self.assertEqual(self.por_tipo("dose"), [])

    def test_marmitas_are_ordered_before_they_run_out_at_two_a_day(self):
        self.marmitas(6)
        a = self.por_tipo("compras")[0]
        self.assertEqual((a["titulo"], a["motivo"]), ("Peça mais marmitas", "Restam 6, o que dá ~3 dias"))

    def test_shopping_action_also_mentions_what_else_is_short(self):
        self.marmitas(6)
        self.prod("Iogurte Natural Whey", 0, papel="lanche")
        self.comer_do_catalogo("Iogurte Natural Whey")
        self.assertEqual(self.por_tipo("compras")[0]["motivo"],
                         "Restam 6, o que dá ~3 dias. Também: iogurte Natural Whey (acabou)")

    def comer_do_catalogo(self, nome):
        pid = self.conn.execute("SELECT id FROM produtos WHERE nome=?", (nome,)).fetchone()[0]
        add(self.conn, "refeicao", {"data": dates.shift(D, -2), "item": nome, "produto_id": pid, "porcoes": 1, **P})

    def test_shopping_action_without_marmitas(self):
        self.marmitas()
        self.prod("Iogurte Natural Whey", 0, papel="lanche")
        self.comer_do_catalogo("Iogurte Natural Whey")
        a = self.por_tipo("compras")[0]
        self.assertEqual((a["titulo"], a["motivo"]), ("Compre iogurte Natural Whey", "Iogurte Natural Whey (acabou)"))

    def test_stale_sleep_asks_for_the_print(self):
        add(self.conn, "sono", {"data": dates.shift(D, -7), "minutos": 420, **P})
        a = self.por_tipo("dados")[-1]
        self.assertEqual((a["titulo"], a["motivo"]), ("Envie o print de sono do Apple Health", "Sem dados há 7 dias"))
        add(self.conn, "sono", {"data": dates.shift(D, -1), "minutos": 420, **P})
        self.assertNotIn("sono", " ".join(a["titulo"] for a in self.por_tipo("dados")))

    def test_sleep_never_recorded(self):
        self.assertEqual(self.por_tipo("dados")[-1]["motivo"], "Ainda sem dados de sono")

    def test_missing_weight_clears_once_logged(self):
        self.assertEqual(self.por_tipo("dados")[0]["titulo"], "Envie o peso da manhã")
        add(self.conn, "peso", {"data": D, "kg": 80, **P})
        self.assertNotIn("peso", " ".join(a["titulo"] for a in self.por_tipo("dados")))

    def test_a_load_to_reduce_shows_until_the_day_is_trained(self):
        for d, carga, reps in ((dates.shift(D, -7), 50, 10), (dates.shift(D, -1), 60, 4)):
            add(self.conn, "treino", {"data": d, "nome": "Costas", "fonte": "app_academia", "confianca": "alta",
                                      "series": [{"exercicio": "Remada", "ordem": i, "reps": reps, "carga_kg": carga}
                                                 for i in (1, 2, 3)]})
        a = self.por_tipo("treino")[0]
        self.assertEqual(a["titulo"], "No treino Costas, reduza Remada para 57,5 kg")
        add(self.conn, "treino", {"data": D, "nome": "Pernas", "fonte": "app_academia", "confianca": "alta"})
        self.assertEqual(self.por_tipo("treino"), [])

    def musculacao(self, d, nome, ex, sets):
        add(self.conn, "treino", {"data": d, "nome": nome, "fonte": "app_academia", "confianca": "alta",
                                  "series": [{"exercicio": ex, "ordem": i + 1, "reps": r, "carga_kg": c}
                                             for i, (r, c) in enumerate(sets)]})

    def test_a_load_to_reduce_waits_for_its_workout_in_the_rotation(self):
        self.musculacao(dates.shift(D, -8), "Costas", "Remada", [(10, 50)] * 3)
        self.musculacao(dates.shift(D, -7), "Pernas", "Leg press", [(12, 100)] * 3)
        self.musculacao(dates.shift(D, -3), "Costas", "Remada", [(10, 50)] * 3)
        self.musculacao(dates.shift(D, -2), "Pernas", "Leg press", [(4, 120)] * 3)  # next Pernas: reduce
        self.assertEqual(self.por_tipo("treino"), [])  # Costas comes first: trained longest ago
        self.musculacao(dates.shift(D, -1), "Costas", "Remada", [(10, 50)] * 3)
        a = self.por_tipo("treino")[0]
        self.assertEqual(a["titulo"], "No treino Pernas, reduza Leg press para 117,5 kg")

    def test_an_exercise_in_two_workouts_reduces_only_in_the_next_ones_prescription(self):
        self.musculacao(dates.shift(D, -8), "Costas", "Panturrilha", [(20, 50)] * 3)
        self.musculacao(dates.shift(D, -6), "Peito", "Panturrilha", [(30, 80)] * 3)
        self.musculacao(dates.shift(D, -3), "Costas", "Panturrilha", [(12, 50)] * 3)  # below 20 − 4: reduce
        self.musculacao(dates.shift(D, -1), "Peito", "Panturrilha", [(30, 80)] * 3)
        a = self.por_tipo("treino")[0]
        self.assertEqual(a["titulo"], "No treino Costas, reduza Panturrilha para 47,5 kg")

    def test_at_most_three_in_priority_order(self):
        pid = add(self.conn, "protocolo", {"nome": "Melatonina", "intervalo_dias": 7, "inicio": "2026-04-01",
                                           "fonte": "prescricao", "confianca": "alta"})
        add(self.conn, "dose", {"protocolo_id": pid, "data": dates.shift(D, -7), **P})
        self.marmitas(6)
        self.assertEqual([a["tipo"] for a in acoes.gerar(self.conn, D)], ["dose", "meta", "compras"])

    def test_nothing_pending(self):
        self.marmitas()
        self.registros_em_dia()
        self.comer(kcal=2250, prot=170)
        self.assertEqual(acoes.gerar(self.conn, D), [])


if __name__ == "__main__":
    unittest.main()
