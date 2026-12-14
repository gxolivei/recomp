import json
import os
import threading
import unittest
import urllib.error
import urllib.request

from recomp import dashboard, dates, server
from recomp.records import add
from tests.helpers import temp_conn
from tests.test_training import add_quadriceps

D = "2026-10-27"


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()

    def test_payload_empty_db_is_valid_json(self):
        p = dashboard.payload(self.conn, D, 30)
        json.dumps(p)
        self.assertEqual(p["composicao"], [])
        self.assertEqual(p["forca"], [])
        self.assertEqual(p["veredito"]["titulo"], "Coletando dados")

    def test_payload_period_scopes_series(self):
        for periodo in (7, 30, 90):
            p = dashboard.payload(self.conn, D, periodo)
            self.assertEqual(len(p["peso"]), periodo)
            self.assertEqual(len(p["proteina"]), periodo)
            self.assertEqual(len(p["sono"]), periodo)
            self.assertEqual(p["peso"][-1]["data"], D)

    def test_payload_weeks_scale_with_period_from_tracking_start(self):
        self.assertEqual(dashboard.payload(self.conn, D, 90)["semanas"], [])
        add(self.conn, "peso", {"data": dates.shift(D, -200), "kg": 82, "fonte": "informado", "confianca": "alta"})
        self.assertEqual(len(dashboard.payload(self.conn, D, 90)["semanas"]), 13)
        self.assertEqual(len(dashboard.payload(self.conn, D, 7)["semanas"]), 4)

    def test_payload_has_estoque(self):
        p = dashboard.payload(self.conn, D, 7)
        self.assertEqual(set(p["estoque"]), {"itens", "grupos", "lista_compras", "contado_em"})
        json.dumps(p)

    def test_payload_carries_real_records(self):
        add(self.conn, "avaliacao", {"data": D, "peso_kg": 80.4, "gord_kg": 16.2, "magra_kg": 64.2,
                                     "gord_pct": 20.15, "fonte": "avaliacao", "confianca": "alta"})
        add_quadriceps(self.conn)
        p = dashboard.payload(self.conn, D, 7)
        self.assertEqual(p["composicao"][0]["magra_kg"], 64.2)
        self.assertIn("Leg press 45°", [f["exercicio"] for g in p["forca"] for f in g["exercicios"]])
        self.assertTrue(p["dias"][-1]["treinou"])

    def test_sessions_carry_the_nights_sleep(self):
        add(self.conn, "sono", {"data": D, "minutos": 420, "fonte": "apple_health", "confianca": "alta"})
        add_quadriceps(self.conn)
        p = dashboard.payload(self.conn, D, 7)
        self.assertEqual(p["forca"][0]["exercicios"][0]["treinos"][0]["sono_h"], 7)

    def test_timeline_tags_by_today(self):
        add(self.conn, "protocolo", {"nome": "Vitamina D", "inicio": D, "fim": "2027-01-19",
                                     "fonte": "prescricao", "confianca": "alta"})
        add(self.conn, "protocolo", {"nome": "Antigo", "inicio": "2026-01-01", "fim": "2026-10-26",
                                     "fonte": "prescricao", "confianca": "alta"})
        tags = {i["titulo"]: i["tag"] for i in dashboard.payload(self.conn, D, 7)["protocolo"]}
        self.assertEqual(tags, {"Início: Vitamina D": "atual", "Início: Antigo": "encerrado"})


class ServerTest(unittest.TestCase):
    def setUp(self):
        temp_conn().close()
        self.srv = server.make_server(0, os.path.join(os.environ["RECOMP_DATA"], "test.db"))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def get(self, path):
        return urllib.request.urlopen(self.base + path, timeout=10)

    def test_api_ok(self):
        r = self.get("/api/dashboard?periodo=30")
        self.assertEqual(r.status, 200)
        self.assertEqual(len(json.loads(r.read())["peso"]), 30)

    def test_api_bad_period(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.get("/api/dashboard?periodo=5")
        self.assertEqual(e.exception.code, 400)

    def test_unknown_path_404(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.get("/../etc/passwd")
        self.assertEqual(e.exception.code, 404)

    def test_index_served(self):
        self.assertIn(b"<html", self.get("/").read())

    def test_index_has_estoque_card(self):
        self.assertIn(b'id="estoque"', self.get("/").read())
        self.assertIn(b"renderEstoque", self.get("/app.js").read())


if __name__ == "__main__":
    unittest.main()
