import unittest

from recomp.dates import shift
from recomp.estoque import situacao
from recomp.plano import fechamento
from recomp.records import add, edit
from tests.helpers import temp_conn

D = "2026-10-27"
META = {"kcal_min": 2200, "kcal_max": 2300, "prot_min": 165, "prot_max": 180, "gord_min": 65}
P = {"fonte": "rotulo", "confianca": "alta"}
CAFE = {"kcal": 109, "prot_g": 26, "gord_g": 0}


def prod(conn, nome, kcal, prot, gord, papel, max_dia=None):
    return add(conn, "produto", {"nome": nome, "kcal": kcal, "prot_g": prot, "carb_g": 0, "gord_g": gord,
                                 "papel": papel, "max_dia": max_dia, **P})


def contar(conn, pid, n, hora="08:00"):
    add(conn, "estoque", {"data": D, "criado_em": f"{D}T{hora}:00-03:00", "produto_id": pid, "tipo": "contagem",
                          "porcoes": n, **P})


def comer(conn, pid, refeicao, data=D):
    add(conn, "refeicao", {"data": data, "criado_em": f"{data}T13:00:00-03:00", "refeicao": refeicao, "item": "x",
                           "produto_id": pid, "porcoes": 1, **P})


def catalog(conn):
    return {
        "mostarda": prod(conn, "Marmita mostarda", 509, 50, 12, "refeicao"),
        "fraca": prod(conn, "Marmita fraca", 285, 15, 6.4, "refeicao"),
        "ovo": prod(conn, "Ovo", 61, 5.3, 4.1, "proteina", 8),
        "azeite": prod(conn, "Azeite", 117, 0, 13, "gordura", 1),
        "iogurte": prod(conn, "Iogurte", 96, 14, 0, "lanche"),
        "atum": prod(conn, "Atum", 162, 33, 3.2, "lanche"),
    }


class PlanoTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        self.p = catalog(self.conn)
        for k, n in (("mostarda", 5), ("fraca", 5), ("ovo", 30), ("azeite", 10), ("iogurte", 4), ("atum", 2)):
            contar(self.conn, self.p[k], n)

    def plan(self, totais=CAFE):
        return fechamento(self.conn, D, totais, META)

    def pairs(self, f):
        return [(i["nome"], i["porcoes"]) for i in f["itens"]]

    def names(self, f, papel=None):
        return [i["nome"] for i in f["itens"] if papel in (None, i["papel"])]

    def test_morning_plans_lunch_and_dinner(self):
        self.assertEqual(sorted(self.names(self.plan(), "refeicao")), ["Marmita fraca", "Marmita mostarda"])

    def test_one_marmita_after_lunch_logged(self):
        comer(self.conn, self.p["mostarda"], "almoco")
        self.assertEqual(self.pairs(self.plan())[0], ("Marmita fraca", 1))

    def test_marmita_least_recently_eaten_first(self):
        comer(self.conn, self.p["fraca"], "jantar", data=shift(D, -2))
        comer(self.conn, self.p["mostarda"], "jantar", data=shift(D, -1))
        comer(self.conn, self.p["fraca"], "almoco")
        self.assertEqual(self.pairs(self.plan())[0], ("Marmita mostarda", 1))

    def test_never_eaten_marmita_before_eaten(self):
        nova = prod(self.conn, "Marmita nova", 450, 40, 10, "refeicao")
        contar(self.conn, nova, 2)
        comer(self.conn, self.p["mostarda"], "jantar", data=shift(D, -1))
        comer(self.conn, self.p["fraca"], "jantar", data=shift(D, -2))
        self.assertEqual(self.names(self.plan(), "refeicao")[0], "Marmita nova")

    def test_same_flavor_twice_only_when_alone(self):
        contar(self.conn, self.p["fraca"], 0, hora="09:00")
        self.assertIn(("Marmita mostarda", 2), self.pairs(self.plan()))

    def test_no_marmita_after_both_logged(self):
        comer(self.conn, self.p["mostarda"], "almoco")
        comer(self.conn, self.p["fraca"], "jantar")
        self.assertEqual(self.names(self.plan(), "refeicao"), [])

    def test_flavor_limited_by_stock(self):
        contar(self.conn, self.p["mostarda"], 1, hora="09:00")
        pairs = self.pairs(self.plan())
        self.assertIn(("Marmita mostarda", 1), pairs)
        self.assertIn(("Marmita fraca", 1), pairs)

    def test_out_of_stock_never_suggested(self):
        contar(self.conn, self.p["mostarda"], 0, hora="09:00")
        self.assertNotIn("Marmita mostarda", self.names(self.plan()))

    def test_lanches_before_eggs_oldest_first(self):
        comer(self.conn, self.p["atum"], "lanche", data=shift(D, -1))
        n = self.names(self.plan())
        self.assertLess(n.index("Iogurte"), n.index("Atum"))
        self.assertLess(n.index("Atum"), n.index("Ovo"))

    def test_max_lanches_counts_eaten_today(self):
        prod(self.conn, "Cottage", 53, 5, 3, "lanche")
        contar(self.conn, self.p["mostarda"], 0, hora="09:00")
        cottage = self.conn.execute("SELECT id FROM produtos WHERE nome='Cottage'").fetchone()[0]
        contar(self.conn, cottage, 4)
        comer(self.conn, self.p["iogurte"], "lanche")
        self.assertEqual(self.names(self.plan({"kcal": 205, "prot_g": 40, "gord_g": 0}), "lanche"), ["Atum"])

    def test_lanches_vary_family(self):
        pedacos = prod(self.conn, "Atum em pedaços", 109, 24, 1.3, "lanche")
        contar(self.conn, pedacos, 3)
        contar(self.conn, self.p["mostarda"], 0, hora="09:00")
        self.assertEqual(sorted(self.names(self.plan(), "lanche")), ["Atum", "Iogurte"])

    def test_eggs_complete_within_max_dia_and_stock(self):
        for k in ("mostarda", "fraca", "iogurte", "atum"):  # only eggs left to bring protein up
            contar(self.conn, self.p[k], 0, hora="09:00")
        self.assertEqual(dict(self.pairs(self.plan()))["Ovo"], 8)
        contar(self.conn, self.p["ovo"], 3, hora="09:00")
        self.assertEqual(dict(self.pairs(self.plan()))["Ovo"], 3)

    def test_no_eggs_uses_next_protein(self):
        frango = prod(self.conn, "Frango", 165, 31, 3.6, "proteina")
        for k in ("ovo", "iogurte", "atum"):
            contar(self.conn, self.p[k], 0, hora="09:00")
        contar(self.conn, frango, 5)
        self.assertIn("Frango", self.names(self.plan()))

    def test_nothing_at_home(self):
        conn = temp_conn()
        catalog(conn)
        f = fechamento(conn, D, CAFE, META)
        self.assertEqual(f["itens"], [])
        self.assertEqual(f["sem_estoque"], ["refeicao", "lanche", "proteina", "gordura"])

    def test_oil_respects_kcal_max(self):
        f = self.plan({"kcal": 2250, "prot_g": 170, "gord_g": 40})
        self.assertEqual(f["itens"], [])
        self.assertEqual(f["falta_depois"]["gord_g"], 25)
        self.assertEqual(f["sem_estoque"], [])

    def test_closes_day_within_limits(self):
        comer(self.conn, self.p["mostarda"], "almoco")
        f = self.plan({"kcal": 1201, "prot_g": 120, "gord_g": 17.9})
        self.assertTrue(165 <= f["projecao"]["prot_g"] <= 180)
        self.assertLessEqual(f["projecao"]["kcal"], 2300)
        self.assertFalse(f["acima_max"])

    def test_morning_plan_never_passes_prot_max(self):
        self.assertLessEqual(self.plan()["projecao"]["prot_g"], 180)

    def test_energy_from_fat_before_eggs(self):
        pasta = prod(self.conn, "Pasta", 91, 4.4, 7.7, "gordura", 2)
        contar(self.conn, pasta, 67)
        comer(self.conn, self.p["mostarda"], "almoco")
        comer(self.conn, self.p["fraca"], "jantar")
        f = self.plan({"kcal": 1300, "prot_g": 170, "gord_g": 70})
        self.assertIn(("Pasta", 2), self.pairs(f))
        self.assertNotIn("Ovo", self.names(f))
        self.assertLessEqual(f["projecao"]["prot_g"], 180)

    def test_energy_from_carbs_before_fat(self):
        banana = prod(self.conn, "Banana", 89, 1.1, 0.3, "carboidrato", 4)
        contar(self.conn, banana, 20)
        comer(self.conn, banana, "cafe")
        comer(self.conn, banana, "cafe")  # the shake's two count toward max_dia
        comer(self.conn, self.p["mostarda"], "almoco")
        comer(self.conn, self.p["fraca"], "jantar")
        f = self.plan({"kcal": 1300, "prot_g": 170, "gord_g": 70})
        self.assertIn(("Banana", 2), self.pairs(f))
        self.assertLess(self.names(f).index("Banana"), self.names(f).index("Azeite"))

    def test_carbs_respect_prot_max(self):
        pao = prod(self.conn, "Pão", 86, 4.6, 2.7, "carboidrato", 4)
        contar(self.conn, pao, 30)
        comer(self.conn, self.p["mostarda"], "almoco")
        comer(self.conn, self.p["fraca"], "jantar")
        f = self.plan({"kcal": 1300, "prot_g": 178, "gord_g": 70})
        self.assertNotIn("Pão", self.names(f))

    def test_lanche_that_would_pass_max_is_skipped(self):
        comer(self.conn, self.p["mostarda"], "almoco")
        comer(self.conn, self.p["fraca"], "jantar")
        f = self.plan({"kcal": 2000, "prot_g": 160, "gord_g": 70})
        self.assertEqual(self.names(f, "lanche"), ["Iogurte"])

    def test_sem_estoque_is_on_shopping_list(self):
        contar(self.conn, self.p["azeite"], 0, hora="09:00")
        f = self.plan()
        self.assertIn("gordura", f["sem_estoque"])
        listed = {c["papel"] for c in situacao(self.conn, D)["lista_compras"]}
        self.assertLessEqual(set(f["sem_estoque"]), listed)

    def test_nothing_counted_yet_still_listed(self):
        conn = temp_conn()
        catalog(conn)
        f = fechamento(conn, D, CAFE, META)
        listed = {c["papel"] for c in situacao(conn, D)["lista_compras"]}
        self.assertLessEqual(set(f["sem_estoque"]), listed)
        self.assertEqual(len(f["sem_estoque"]), 4)

    def test_max_dia_zero_never_suggested(self):
        edit(self.conn, "produto", self.p["ovo"], {"max_dia": 0})
        self.assertNotIn("Ovo", self.names(self.plan()))

    def test_lanche_with_parenthetical_name(self):
        x = prod(self.conn, "(Marca X)", 100, 20, 1, "lanche")
        contar(self.conn, x, 2)
        self.assertIsNotNone(self.plan())

    def test_without_target(self):
        self.assertIsNone(fechamento(self.conn, D, CAFE, None))


if __name__ == "__main__":
    unittest.main()
