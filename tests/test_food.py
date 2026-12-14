import unittest

from recomp.food import day_totals, normalize_label
from recomp.records import add, edit, list_records, remove
from tests.helpers import temp_conn

D = "2026-10-27"


def meal(conn, item, kcal, prot=0, **kw):
    return add(conn, "refeicao", {"data": D, "item": item, "kcal": kcal, "prot_g": prot,
                                  "fonte": "estimativa", "confianca": "media", **kw})


class FoodTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()

    def test_meu_bem_label_corrected(self):
        kcal, nota = normalize_label(124, 15, 45, 6.4, 6.1)
        self.assertAlmostEqual(kcal, 285, delta=3)
        self.assertIn("124", nota)

    def test_coherent_label_kept(self):
        self.assertEqual(normalize_label(108, 27, 1, 0.5, 0), (108, None))

    def test_product_stores_corrected_kcal(self):
        pid = add(self.conn, "produto", {"nome": "Marmita frango", "kcal_rotulo": 124, "prot_g": 15, "carb_g": 45,
                                         "gord_g": 6.4, "fibra_g": 6.1, "fonte": "rotulo", "confianca": "alta"})
        p = list_records(self.conn, "produto")[0]
        self.assertEqual(p["id"], pid)
        self.assertAlmostEqual(p["kcal"], 285, delta=3)
        self.assertEqual(p["kcal_rotulo"], 124)
        self.assertIn("124", p["nota"])

    def test_entry_from_product_scales(self):
        pid = add(self.conn, "produto", {"nome": "Whey", "kcal": 108, "prot_g": 27, "carb_g": 1, "gord_g": 0.5,
                                         "fonte": "rotulo", "confianca": "alta"})
        add(self.conn, "refeicao", {"data": D, "item": "Whey", "produto_id": pid, "porcoes": 2})
        r = list_records(self.conn, "refeicao")[0]
        self.assertEqual((r["kcal"], r["prot_g"], r["fonte"]), (216, 54, "rotulo"))

    def test_edit_and_remove_recompute_totals(self):
        meal(self.conn, "ovos", 143, 12.6)
        butter = meal(self.conn, "manteiga", 36)
        self.assertEqual(day_totals(self.conn, D)["kcal"], 179)
        edit(self.conn, "refeicao", butter, {"kcal": 45})
        self.assertEqual(day_totals(self.conn, D)["kcal"], 188)
        remove(self.conn, "refeicao", butter)
        t = day_totals(self.conn, D)
        self.assertEqual((t["kcal"], t["prot_g"], len(t["itens"])), (143, 12.6, 1))

    def test_edit_with_label_renormalizes(self):
        rid = meal(self.conn, "marmita", 124, 15, carb_g=45, gord_g=6.4, fibra_g=6.1)
        edit(self.conn, "refeicao", rid, {"kcal_rotulo": 124})
        self.assertAlmostEqual(list_records(self.conn, "refeicao")[0]["kcal"], 285, delta=3)

    def test_items_ordered_by_meal_when_no_time(self):
        meal(self.conn, "marmita", 285, hora="15:02", refeicao="almoco")
        meal(self.conn, "ovos", 143, refeicao="cafe")
        self.assertEqual([i["item"] for i in day_totals(self.conn, D)["itens"]], ["ovos", "marmita"])

    def test_edit_porcoes_rescales(self):
        pid = add(self.conn, "produto", {"nome": "Ovo", "kcal": 72, "prot_g": 6.3, "fonte": "estimativa",
                                         "confianca": "media"})
        rid = add(self.conn, "refeicao", {"data": D, "item": "Ovos", "produto_id": pid, "porcoes": 2})
        edit(self.conn, "refeicao", rid, {"porcoes": 4})
        r = list_records(self.conn, "refeicao")[0]
        self.assertEqual((r["kcal"], r["prot_g"]), (288, 25.2))

    def test_empty_day(self):
        t = day_totals(self.conn, D)
        self.assertEqual((t["kcal"], t["itens"]), (0, []))


if __name__ == "__main__":
    unittest.main()
