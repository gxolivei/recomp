import unittest
from unittest import mock

from recomp import routine
from recomp.food import day_totals
from recomp.records import add
from tests.helpers import temp_conn

D = "2026-10-27"


def seed_routine(conn):
    whey = add(conn, "produto", {"nome": "Whey", "kcal": 108, "prot_g": 27, "fonte": "rotulo", "confianca": "media"})
    banana = add(conn, "produto", {"nome": "Banana", "kcal": 89, "prot_g": 1.1, "fonte": "estimativa",
                                   "confianca": "media"})
    shake = add(conn, "rotina", {"nome": "Whey do café", "produto_id": whey, "refeicao": "cafe", "dias": "diario",
                         "inicio": D})
    bananas = add(conn, "rotina", {"nome": "2 bananas", "produto_id": banana, "porcoes": 2, "refeicao": "cafe",
                                   "dias": "diario", "inicio": D})
    post = add(conn, "rotina", {"nome": "Whey pós-treino", "produto_id": whey, "refeicao": "pos_treino",
                                "dias": "treino", "inicio": D})
    return shake, bananas, post


class RoutineTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        self.shake, self.bananas, self.post = seed_routine(self.conn)
        p = mock.patch("recomp.dates.today", return_value=D)
        p.start()
        self.addCleanup(p.stop)

    def count(self):
        return self.conn.execute("SELECT count(*) FROM refeicoes WHERE data=?", (D,)).fetchone()[0]

    def test_idempotent(self):
        routine.ensure_routine(self.conn, D)
        n = self.count()
        self.assertEqual(n, 2)
        self.assertEqual(routine.ensure_routine(self.conn, D), [])
        self.assertEqual(self.count(), n)

    def test_entries_marked_as_routine(self):
        t = day_totals(self.conn, D)
        self.assertEqual({i["origem"] for i in t["itens"]}, {"rotina"})
        self.assertEqual(t["kcal"], 108 + 178)

    def test_skip_removes_and_blocks(self):
        routine.ensure_routine(self.conn, D)
        routine.skip(self.conn, D, self.shake)
        self.assertEqual(day_totals(self.conn, D)["kcal"], 178)
        routine.unskip(self.conn, D, self.shake)
        self.assertEqual(day_totals(self.conn, D)["kcal"], 286)

    def test_post_workout_whey_only_on_training_days(self):
        self.assertNotIn("Whey pós-treino", [i["item"] for i in day_totals(self.conn, D)["itens"]])
        add(self.conn, "treino", {"data": D, "nome": "Quadríceps", "fonte": "app_academia", "confianca": "alta"})
        self.assertIn("Whey pós-treino", [i["item"] for i in day_totals(self.conn, D)["itens"]])

    def test_exception_breakfast_not_double_counted(self):
        routine.skip(self.conn, D, self.shake)
        routine.skip(self.conn, D, self.bananas)
        add(self.conn, "refeicao", {"data": D, "item": "ovos mexidos", "kcal": 143, "prot_g": 12.6,
                                    "fonte": "estimativa", "confianca": "media"})
        self.assertEqual(day_totals(self.conn, D)["kcal"], 143)

    def test_no_materialization_before_routine_start(self):
        self.assertEqual(routine.ensure_routine(self.conn, "2026-10-26"), [])
        self.assertEqual(day_totals(self.conn, "2026-10-26")["itens"], [])

    def test_rm_routine_item_stays_removed(self):
        from recomp.records import remove
        routine.ensure_routine(self.conn, D)
        rid = self.conn.execute("SELECT id FROM refeicoes WHERE rotina_id=?", (self.shake,)).fetchone()[0]
        remove(self.conn, "refeicao", rid)
        self.assertNotIn("Whey do café", [i["item"] for i in day_totals(self.conn, D)["itens"]])

    def test_no_future_materialization(self):
        self.assertEqual(routine.ensure_routine(self.conn, "2026-10-28"), [])


if __name__ == "__main__":
    unittest.main()
