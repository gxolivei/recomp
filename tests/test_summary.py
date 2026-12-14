import contextlib
import io
import json
import os
import unittest

from recomp import dates
from recomp.cli import main
from recomp.records import add
from recomp.summary import resumo
from tests.helpers import temp_conn

D = "2026-10-27"
P = {"fonte": "informado", "confianca": "alta"}
KEYS = {"data", "totais", "meta", "faltam", "fechamento", "progressao", "itens", "treino", "sono", "peso", "media7", "prot_gkg", "semana",
        "veredito", "acoes", "proposta_pendente", "proximas_doses", "avisos", "estoque"}


class SummaryTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()

    def test_resumo_today_shape(self):
        r = resumo(self.conn, D)
        self.assertEqual(set(r), KEYS)
        self.assertIsNone(r["meta"])
        json.dumps(r)

    def test_actions_only_for_today_or_later(self):
        self.assertEqual(resumo(self.conn, D)["acoes"], [])  # a past date has nothing left to do
        self.assertTrue(resumo(self.conn, dates.today())["acoes"])

    def test_progression_lists_the_other_rep_prescription(self):
        for data, nome, reps, carga in (("2026-10-20", "Quadríceps", 20, 72.5), ("2026-10-27", "Glúteo", 12, 95)):
            add(self.conn, "treino", {"data": data, "nome": nome, "fonte": "app_academia", "confianca": "alta",
                                      "series": [{"exercicio": "Panturrilha", "reps": reps, "carga_kg": carga}]})
        e = resumo(self.conn, "2026-10-27")["progressao"]["exercicios"][0]
        self.assertEqual((e["carga"], e["reps_alvo"]), (97.5, 12))
        self.assertEqual(e["outras_prescricoes"], [{"treino": "Quadríceps", "acao": "subir", "carga": 75, "reps_alvo": 20}])

    def test_faltam_protein(self):
        add(self.conn, "meta", {"vigente_desde": D, "kcal_min": 2200, "kcal_max": 2300, "prot_min": 165,
                                "prot_max": 180, "gord_min": 65, "sono_h": 7})
        add(self.conn, "refeicao", {"data": D, "item": "x", "kcal": 732, "prot_g": 62, "fonte": "estimativa",
                                    "confianca": "media"})
        r = resumo(self.conn, D)
        self.assertEqual({k: r["faltam"][k] for k in ("kcal", "prot_g")}, {"kcal": 1468, "prot_g": 103})
        self.assertIn("estimativas no dia: 1 itens", r["avisos"])

    def test_estoque_in_resumo(self):
        ovo = add(self.conn, "produto", {"nome": "Ovo", "kcal": 61, "prot_g": 5.3, **P})
        y = "2026-10-26"
        add(self.conn, "estoque", {"data": y, "criado_em": f"{y}T08:00:00-03:00", "produto_id": ovo,
                                   "tipo": "contagem", "porcoes": 3, **P})
        for d in (y, D):
            add(self.conn, "refeicao", {"data": d, "criado_em": f"{d}T12:00:00-03:00", "item": "ovo",
                                        "produto_id": ovo, "porcoes": 1, **P})
        r = resumo(self.conn, D)
        self.assertEqual(r["estoque"]["acabando"][0]["nome"], "Ovo")
        self.assertTrue(any(a.startswith("estoque: Ovo") for a in r["avisos"]))

    def test_next_dose(self):
        pid = add(self.conn, "protocolo", {"nome": "Vitamina D3", "dose": "2000 UI", "intervalo_dias": 10,
                                           "inicio": D, "fonte": "prescricao", "confianca": "alta"})
        add(self.conn, "protocolo", {"nome": "Zinco quelado", "dose": "50 mg", "fonte": "prescricao", "confianca": "alta"})
        r = resumo(self.conn, D)
        self.assertEqual(r["proximas_doses"], [{"nome": "Vitamina D3", "ultima": None, "proxima": D}])  # first application = inicio
        add(self.conn, "dose", {"protocolo_id": pid, "data": D, **P})
        self.assertEqual(resumo(self.conn, D)["proximas_doses"][0]["proxima"], "2026-11-06")

    def test_schedule_change_uses_new_start(self):
        old = add(self.conn, "protocolo", {"nome": "Vitamina D", "intervalo_dias": 15, "fim": "2026-10-28",
                                           "fonte": "prescricao", "confianca": "alta"})
        add(self.conn, "protocolo", {"nome": "Vitamina D", "intervalo_dias": 10, "inicio": "2026-10-29",
                                     "fonte": "prescricao", "confianca": "alta"})
        add(self.conn, "dose", {"protocolo_id": old, "data": "2026-10-15", **P})
        self.assertEqual(resumo(self.conn, D)["proximas_doses"],
                         [{"nome": "Vitamina D", "ultima": None, "proxima": "2026-10-29"}])

    def test_ended_protocol_not_listed(self):
        add(self.conn, "protocolo", {"nome": "Vitamina D (antigo)", "intervalo_dias": 15, "fim": "2026-10-26",
                                     "fonte": "prescricao", "confianca": "alta"})
        self.assertEqual(resumo(self.conn, D)["proximas_doses"], [])

    def test_label_divergence_warning(self):
        add(self.conn, "refeicao", {"data": D, "item": "Marmita Y", "kcal_rotulo": 124, "prot_g": 15, "carb_g": 45,
                                    "gord_g": 6.4, "fibra_g": 6.1, "fonte": "rotulo", "confianca": "alta"})
        self.assertIn("rótulo divergente em Marmita Y", resumo(self.conn, D)["avisos"])

    def test_add_prints_resumo(self):
        os.environ["RECOMP_DB"] = os.path.join(os.environ["RECOMP_DATA"], "test.db")
        self.addCleanup(os.environ.pop, "RECOMP_DB", None)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main(["add", "peso", json.dumps({"data": D, "kg": 80.4, **P})])
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["resumo"]["peso"], 80.4)


if __name__ == "__main__":
    unittest.main()
