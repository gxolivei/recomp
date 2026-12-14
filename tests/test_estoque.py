import itertools
import unittest
from unittest import mock

from recomp import routine
from recomp.dates import shift
from recomp.estoque import avisos, nome_curto, saldo, situacao
from recomp.records import ValidationError, add, edit, remove
from tests.helpers import temp_conn

D = "2026-10-27"
P = {"fonte": "informado", "confianca": "alta"}


def ts(data, hora):
    return f"{data}T{hora}:00-03:00"


def _mov(conn, pid, tipo, n, data, hora):
    return add(conn, "estoque", {"data": data, "criado_em": ts(data, hora), "produto_id": pid, "tipo": tipo,
                                 "porcoes": n, **P})


def contar(conn, pid, n, data=D, hora="08:00"):
    return _mov(conn, pid, "contagem", n, data, hora)


def comprar(conn, pid, n, data=D, hora="09:00"):
    return _mov(conn, pid, "compra", n, data, hora)


def descartar(conn, pid, n, data=D, hora="10:00"):
    return _mov(conn, pid, "descarte", n, data, hora)


def comer(conn, pid, n, data=D, hora="12:00"):
    return add(conn, "refeicao", {"data": data, "criado_em": ts(data, hora), "item": "x", "produto_id": pid,
                                  "porcoes": n, **P})


def rotina(conn, pid, inicio=D):
    return add(conn, "rotina", {"nome": "r", "produto_id": pid, "dias": "diario", "inicio": inicio})


def prod(conn, nome, **kw):
    return add(conn, "produto", {"nome": nome, "kcal": 61, "prot_g": 5.3, "carb_g": 0.6, "gord_g": 4.1,
                                 "fonte": "rotulo", "confianca": "alta", **kw})


def mov(conn, pid, tipo, **kw):
    return add(conn, "estoque", {"data": D, "produto_id": pid, "tipo": tipo, "fonte": "informado",
                                 "confianca": "alta", **kw})


class MovimentoTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        self.ovo = prod(self.conn, "Ovo", porcoes_embalagem=30, unidade="un.", embalagem_desc="cartela")

    def row(self, mid):
        return self.conn.execute("SELECT * FROM estoque WHERE id=?", (mid,)).fetchone()

    def test_add_compra_with_porcoes(self):
        r = self.row(mov(self.conn, self.ovo, "compra", porcoes=30))
        self.assertEqual((r["tipo"], r["porcoes"]), ("compra", 30.0))
        self.assertTrue(r["criado_em"].startswith("20"))

    def test_embalagens_converted(self):
        self.assertEqual(self.row(mov(self.conn, self.ovo, "compra", embalagens=2))["porcoes"], 60.0)

    def test_embalagens_without_porcoes_embalagem_raises(self):
        banana = prod(self.conn, "Banana")
        with self.assertRaises(ValidationError) as cm:
            mov(self.conn, banana, "compra", embalagens=1)
        self.assertIn("porcoes_embalagem", str(cm.exception))

    def test_tipo_invalid_raises(self):
        with self.assertRaises(ValidationError):
            mov(self.conn, self.ovo, "venda", porcoes=1)

    def test_negative_porcoes_raises(self):
        with self.assertRaises(ValidationError):
            mov(self.conn, self.ovo, "descarte", porcoes=-1)

    def test_edit_embalagens_converted(self):
        mid = mov(self.conn, self.ovo, "compra", porcoes=5)
        edit(self.conn, "estoque", mid, {"embalagens": 1})
        self.assertEqual(self.row(mid)["porcoes"], 30.0)



class SaldoTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        self.ovo = prod(self.conn, "Ovo")

    def test_contagem_then_consumo(self):
        contar(self.conn, self.ovo, 12)
        comer(self.conn, self.ovo, 4)
        self.assertEqual(saldo(self.conn, self.ovo), 8.0)
        self.assertEqual(situacao(self.conn, D)["contado_em"], D)

    def test_compra_soma_descarte_subtrai(self):
        contar(self.conn, self.ovo, 10)
        comprar(self.conn, self.ovo, 30)
        descartar(self.conn, self.ovo, 2)
        self.assertEqual(saldo(self.conn, self.ovo), 38.0)

    def test_first_movement_is_anchor(self):
        comer(self.conn, self.ovo, 4, data=shift(D, -1))
        comer(self.conn, self.ovo, 4)
        comprar(self.conn, self.ovo, 30, hora="20:00")
        self.assertEqual(saldo(self.conn, self.ovo), 30.0)

    def test_uncontrolled_is_none(self):
        comer(self.conn, self.ovo, 2)
        self.assertIsNone(saldo(self.conn, self.ovo))

    def test_backdated_meal_before_anchor_not_subtracted(self):
        contar(self.conn, self.ovo, 12, hora="10:00")
        add(self.conn, "refeicao", {"data": shift(D, -1), "criado_em": ts(D, "11:00"), "item": "4 ovos",
                                    "produto_id": self.ovo, "porcoes": 4, **P})
        self.assertEqual(saldo(self.conn, self.ovo), 12.0)

    def test_same_day_meal_after_count_subtracted(self):
        contar(self.conn, self.ovo, 12, hora="10:00")
        comer(self.conn, self.ovo, 2, hora="11:00")
        self.assertEqual(saldo(self.conn, self.ovo), 10.0)

    def test_contagem_materializes_routine_first(self):
        whey = prod(self.conn, "Whey")
        rotina(self.conn, whey)
        clock = (f"{D}T08:00:{s:02d}-03:00" for s in itertools.count())
        with mock.patch("recomp.dates.now_iso", side_effect=lambda: next(clock)):
            add(self.conn, "estoque", {"data": D, "produto_id": whey, "tipo": "contagem", "porcoes": 15, **P})
            routine.ensure_routine(self.conn, D)
        self.assertEqual(saldo(self.conn, whey), 15.0)
        routine.ensure_routine(self.conn, shift(D, 1))
        self.assertEqual(saldo(self.conn, whey), 14.0)

    def test_routine_materialized_after_count_same_day_not_subtracted(self):
        bc = prod(self.conn, "Pré-treino X")
        add(self.conn, "rotina", {"nome": "BC", "produto_id": bc, "dias": "treino", "inicio": D})
        clock = (f"{D}T08:00:{s:02d}-03:00" for s in itertools.count())
        with mock.patch("recomp.dates.now_iso", side_effect=lambda: next(clock)):
            add(self.conn, "estoque", {"data": D, "produto_id": bc, "tipo": "contagem", "porcoes": 20, **P})
            add(self.conn, "treino", {"data": D, "nome": "Treino", **P})  # logged after the count
            routine.ensure_routine(self.conn, D)
        self.assertEqual(saldo(self.conn, bc), 20.0)

    def test_edit_and_rm_meal_recalculates(self):
        contar(self.conn, self.ovo, 12)
        mid = comer(self.conn, self.ovo, 4)
        edit(self.conn, "refeicao", mid, {"porcoes": 2})
        self.assertEqual(saldo(self.conn, self.ovo), 10.0)
        remove(self.conn, "refeicao", mid)
        self.assertEqual(saldo(self.conn, self.ovo), 12.0)

    def test_skip_routine_returns(self):
        whey = prod(self.conn, "Whey")
        rid = rotina(self.conn, whey)
        add(self.conn, "estoque", {"data": D, "produto_id": whey, "tipo": "contagem", "porcoes": 15, **P})
        routine.ensure_routine(self.conn, shift(D, 1))
        self.assertEqual(saldo(self.conn, whey), 14.0)
        routine.skip(self.conn, shift(D, 1), rid)
        self.assertEqual(saldo(self.conn, whey), 15.0)

    def test_negative_clamped_and_flagged(self):
        contar(self.conn, self.ovo, 1)
        comer(self.conn, self.ovo, 3)
        sit = situacao(self.conn, D)
        it = sit["itens"][0]
        self.assertEqual((it["saldo"], it["inconsistente"]), (0.0, True))
        self.assertIn("estoque: Ovo com consumo maior que o estoque — confirmar contagem", avisos(sit))


class SituacaoTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        self.ovo = prod(self.conn, "Ovo", unidade="un.", embalagem_desc="cartela", porcoes_embalagem=30)

    def item(self, hoje, pid):
        return next(i for i in situacao(self.conn, hoje)["itens"] if i["produto_id"] == pid)

    def test_ritmo_window_from_first_consumption(self):
        contar(self.conn, self.ovo, 30)
        for k in range(3):
            comer(self.conn, self.ovo, 2, data=shift(D, k))
        self.assertEqual(self.item(shift(D, 2), self.ovo)["ritmo"], 2.0)

    def test_ritmo_capped_at_14_days(self):
        for k in range(20):
            comer(self.conn, self.ovo, 1, data=shift(D, -k))
        contar(self.conn, self.ovo, 100, hora="23:00")
        self.assertEqual(self.item(D, self.ovo)["ritmo"], 1.0)

    def test_dias_and_acabando(self):
        comer(self.conn, self.ovo, 2, data=shift(D, -1))
        comer(self.conn, self.ovo, 2)
        contar(self.conn, self.ovo, 5, hora="23:00")
        it = self.item(D, self.ovo)
        self.assertEqual((it["dias"], it["status"]), (2.5, "acabando"))
        contar(self.conn, self.ovo, 10, hora="23:30")
        it = self.item(D, self.ovo)
        self.assertEqual((it["dias"], it["status"]), (5.0, "ok"))

    def test_acabou_recent_consumption(self):
        contar(self.conn, self.ovo, 1, data=shift(D, -1))
        comer(self.conn, self.ovo, 1, data=shift(D, -1))
        sit = situacao(self.conn, D)
        self.assertEqual(sit["itens"][0]["status"], "acabou")
        self.assertIn("estoque: Ovo acabou", avisos(sit))

    def test_acabou_if_in_active_rotina(self):
        creatina = prod(self.conn, "Creatina")
        rotina(self.conn, creatina, inicio=shift(D, 1))
        contar(self.conn, creatina, 0)
        self.assertEqual(self.item(D, creatina)["status"], "acabou")

    def test_parado_no_alert(self):
        comer(self.conn, self.ovo, 1, data=shift(D, -20))
        contar(self.conn, self.ovo, 0)
        sit = situacao(self.conn, D)
        self.assertEqual(sit["itens"][0]["status"], "parado")
        self.assertEqual(sit["lista_compras"], [])
        self.assertFalse([a for a in avisos(sit) if a.startswith("estoque:")])

    def test_marmitas_grouped(self):
        a = prod(self.conn, "Marmitas X — frango na mostarda, arroz", papel="refeicao")
        b = prod(self.conn, "Marmitas X — frango ao curry, grão de bico", papel="refeicao")
        for k in (-2, -1, 0):
            comer(self.conn, a, 1, data=shift(D, k))
        contar(self.conn, a, 2, hora="23:00")
        contar(self.conn, b, 1, hora="23:00")
        sit = situacao(self.conn, D)
        g = sit["grupos"][0]
        self.assertEqual((g["grupo"], g["saldo"], g["dias"], g["status"]), ("marmitas", 3.0, 1.5, "acabando"))
        self.assertEqual({s["produto_id"] for s in g["sabores"]}, {a, b})
        self.assertNotIn(a, [i["produto_id"] for i in sit["itens"]])
        self.assertIn(("Marmitas", "acabando"), [(c["nome"], c["status"]) for c in sit["lista_compras"]])

    def test_lista_sugerido_embalagens(self):
        comer(self.conn, self.ovo, 6)
        contar(self.conn, self.ovo, 10, hora="23:00")
        c = situacao(self.conn, D)["lista_compras"][0]
        self.assertEqual((c["nome"], c["sugerido"], c["unidade"]), ("Ovo", 2, "cartela"))

    def test_lista_sugerido_porcoes_without_package(self):
        banana = prod(self.conn, "Banana", unidade="un.")
        comer(self.conn, banana, 2)
        contar(self.conn, banana, 3, hora="23:00")
        c = situacao(self.conn, D)["lista_compras"][0]
        self.assertEqual((c["nome"], c["sugerido"], c["unidade"]), ("Banana", 11, "un."))

    def test_lista_faltando_proteina(self):
        edit(self.conn, "produto", self.ovo, {"papel": "proteina"})
        iogurte = prod(self.conn, "Iogurte", papel="lanche")
        contar(self.conn, self.ovo, 0)
        contar(self.conn, iogurte, 0)
        lista = situacao(self.conn, D)["lista_compras"]
        faltando = [(c["nome"], c["papel"]) for c in lista if c["status"] == "faltando"]
        self.assertEqual(faltando, [("Lanche de proteína (iogurte)", "lanche"), ("Proteína (ovo)", "proteina")])

    def test_lista_order(self):
        a, b, c = (prod(self.conn, n) for n in ("Aa", "Bb", "Cc"))
        comer(self.conn, a, 1)
        contar(self.conn, a, 0, hora="23:00")
        comer(self.conn, b, 2)
        contar(self.conn, b, 5, hora="23:00")
        comer(self.conn, c, 2)
        contar(self.conn, c, 2, hora="23:00")
        self.assertEqual([x["nome"] for x in situacao(self.conn, D)["lista_compras"]], ["Aa", "Cc", "Bb"])

    def test_empty_before_first_count(self):
        self.assertEqual(situacao(self.conn, D), {"itens": [], "grupos": [], "lista_compras": [], "contado_em": None})

    def test_nome_curto(self):
        self.assertEqual(nome_curto("Marmitas X — frango ao curry, grão de bico e legumes (vagem)"),
                         "frango ao curry")

    def test_aviso_dias_format(self):
        def sit(dias):
            return {"grupos": [], "lista_compras": [], "itens": [
                {"nome_curto": "Ovo", "status": "acabando", "dias": dias, "inconsistente": False}]}
        self.assertEqual(avisos(sit(1.5)), ["estoque: Ovo ~1,5 dia"])
        self.assertEqual(avisos(sit(2.0)), ["estoque: Ovo ~2 dias"])


class CoberturaTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()

    def test_marmitas_cover_two_a_day_even_if_the_recent_rate_is_lower(self):
        m = prod(self.conn, "Marmita A", papel="refeicao")
        contar(self.conn, m, 7, data=shift(D, -3))
        comer(self.conn, m, 1, data=shift(D, -1))
        g = situacao(self.conn, D)["grupos"][0]
        self.assertEqual((g["saldo"], g["ritmo"], g["dias"], g["status"]), (6.0, 2, 3.0, "acabando"))

    def test_a_sibling_in_stock_covers_the_family(self):
        velho, novo = prod(self.conn, "Pão de padaria"), prod(self.conn, "Pão de forma")
        contar(self.conn, velho, 2, data=shift(D, -2))
        comer(self.conn, velho, 2, data=shift(D, -2), hora="12:00")
        comer(self.conn, velho, 2, data=shift(D, -1), hora="12:00")
        contar(self.conn, velho, 2, data=shift(D, -1), hora="13:00")
        comprar(self.conn, novo, 13)
        sit = situacao(self.conn, D)
        self.assertEqual(sit["lista_compras"], [])
        self.assertEqual(avisos(sit), [])

    def test_without_a_sibling_the_alert_stays(self):
        velho = prod(self.conn, "Pão de padaria")
        contar(self.conn, velho, 2, data=shift(D, -2))
        comer(self.conn, velho, 2, data=shift(D, -2), hora="12:00")
        comer(self.conn, velho, 2, data=shift(D, -1), hora="12:00")
        contar(self.conn, velho, 2, data=shift(D, -1), hora="13:00")
        self.assertIn("Pão de padaria", [c["nome"] for c in situacao(self.conn, D)["lista_compras"]])


if __name__ == "__main__":
    unittest.main()
