import http.client
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock

from recomp import attachments, db, server
from recomp.records import add
from tests.helpers import temp_conn

EX = "Remada"


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        self.data = Path(os.environ["RECOMP_DATA"])
        self.dbp = str(self.data / "test.db")
        (self.data / "academia.json").write_text(json.dumps({"login": "usuario@example.com", "host": "pc.tailnet.ts.net"}))
        add(self.conn, "exercicio", {"nome": EX, "grupo": "Costas"})
        add(self.conn, "treino", {"data": "2026-12-01", "nome": "Costas", "fonte": "app_academia", "confianca": "alta",
                                  "series": [{"exercicio": EX, "ordem": 1, "reps": 12, "carga_kg": 30}]})
        self.conn.commit()
        self.port = self.start("local")
        self.tport = self.start("tailnet")

    def start(self, modo):
        srv = server.make_server(0, self.dbp, modo=modo)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv.server_address[1]

    def req(self, method, path, body=None, login=None, raw=False, port=None, headers=None):
        headers = {"Content-Type": "application/json", **(headers or {})}
        if (port or self.port) == getattr(self, "tport", None) and "Host" not in headers:
            headers["Host"] = f"pc.tailnet.ts.net:{port}"
        if login:
            headers["Tailscale-User-Login"] = login
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(f"http://127.0.0.1:{port or self.port}{path}", data=data, method=method,
                                   headers=headers)
        try:
            with urllib.request.urlopen(r) as resp:
                b = resp.read()
                return resp.status, (b if raw else json.loads(b)), resp
        except urllib.error.HTTPError as e:
            b = e.read()
            try:
                return e.code, (b if raw else json.loads(b)), e
            except ValueError:
                return e.code, b, e

    def n(self, table):
        c = db.connect(self.dbp)
        try:
            return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        finally:
            c.close()

    def serie(self, **kw):
        return {"data": "2026-12-02", "nome": "Costas", "exercicio": EX, "reps": 10, "carga_kg": 32,
                "cliente_id": "c1", **kw}

    def test_post_serie_twice_same_cliente_id_one_row(self):
        a = self.req("POST", "/api/serie", self.serie())
        b = self.req("POST", "/api/serie", self.serie())
        self.assertEqual((a[0], b[0]), (200, 200))
        self.assertEqual(a[1]["id"], b[1]["id"])
        self.assertEqual(self.n("series"), 2)
        self.assertEqual(a[1]["plano"]["treino"], "Costas")

    def test_set_is_kept_when_the_plan_fails(self):
        with mock.patch.object(server.academia, "plano_hoje", side_effect=RuntimeError("boom")), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            code, body, _ = self.req("POST", "/api/serie", self.serie())
        self.assertEqual(code, 200)
        self.assertIsNone(body["plano"])
        self.assertEqual(self.n("series"), 2)
        c = db.connect(self.dbp)
        try:
            self.assertEqual(c.execute("SELECT carga_kg FROM series WHERE id=?", (body["id"],)).fetchone()[0], 32)
        finally:
            c.close()
        self.assertIn("RuntimeError: boom", err.getvalue())

    def test_post_serie_invalid_leaves_no_orphan_treino(self):
        before = self.n("treinos")
        code, body, _ = self.req("POST", "/api/serie", self.serie(data="2026-12-03", reps="abc", cliente_id="c2"))
        self.assertEqual(code, 400)
        self.assertIn("erro", body)
        self.assertEqual(self.n("treinos"), before)

    def test_patch_and_delete_serie_update_plan(self):
        sid = self.req("POST", "/api/serie", self.serie())[1]["id"]
        code, body, _ = self.req("PATCH", f"/api/serie/{sid}", {"reps": 8})
        self.assertEqual(code, 200)
        self.assertEqual(body["plano"]["treino"], "Costas")
        self.assertEqual(self.n("series"), 2)
        code, body, _ = self.req("DELETE", f"/api/serie/{sid}")
        self.assertEqual(code, 200)
        self.assertIn("plano", body)
        self.assertEqual(self.n("series"), 1)
        self.assertEqual(self.req("DELETE", f"/api/serie/{sid}")[0], 400)

    def test_patch_tecnica_only_cadencia(self):
        add(self.conn, "tecnica", {"exercicio": EX, "padrao": "remada", "cadencia": "3-1-1-0", "erros": ["x"]})
        self.conn.commit()
        code, body, _ = self.req("PATCH", f"/api/tecnica/{EX}", {"cadencia": "2-0-1-0"})
        self.assertEqual(code, 200)
        self.assertEqual(body["tecnica"]["cadencia"], "2-0-1-0")
        self.assertEqual(self.req("PATCH", f"/api/tecnica/{EX}", {"cadencia": "lento"})[0], 400)
        self.assertEqual(self.req("PATCH", f"/api/tecnica/{EX}", {"cadencia": "2-0-1-0", "erros": []})[0], 400)
        self.assertEqual(self.req("PATCH", "/api/tecnica/Fantasma", {"cadencia": "2-0-1-0"})[0], 400)
        self.assertEqual(self.req("GET", f"/api/exercicio/{EX}")[1]["tecnica"]["erros"], ["x"])

    def test_tailnet_wrong_login_403(self):
        code, body, _ = self.req("POST", "/api/serie", self.serie(), login="outro@example.com", port=self.tport)
        self.assertEqual((code, body), (403, {"erro": "acesso negado"}))
        self.assertEqual(self.req("GET", "/api/maquinas", login="outro@example.com", port=self.tport)[0], 403)
        self.assertEqual(self.n("series"), 1)

    def test_tailnet_right_login_200_and_no_header_403(self):
        self.assertEqual(self.req("GET", "/api/maquinas", login="usuario@example.com", port=self.tport)[0], 200)
        self.assertEqual(self.req("GET", "/api/maquinas", port=self.tport)[0], 403)

    def test_tailnet_login_file_missing_403(self):
        (self.data / "academia.json").unlink()
        self.assertEqual(self.req("GET", "/api/maquinas", login="usuario@example.com", port=self.tport)[0], 403)

    def test_tailnet_host_must_match_file(self):
        ok = {"Host": "pc.tailnet.ts.net"}
        self.assertEqual(self.req("GET", "/api/maquinas", login="usuario@example.com", port=self.tport,
                                  headers={"Host": "evil.com"})[0], 403)
        self.assertEqual(self.req("GET", "/api/maquinas", login="usuario@example.com", port=self.tport,
                                  headers=ok)[0], 200)
        (self.data / "academia.json").write_text(json.dumps({"login": "usuario@example.com"}))
        self.assertEqual(self.req("GET", "/api/maquinas", login="usuario@example.com", port=self.tport,
                                  headers=ok)[0], 403)

    def test_delete_without_json_content_type_415(self):
        sid = self.req("POST", "/api/serie", self.serie())[1]["id"]
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/serie/{sid}", method="DELETE")
        with self.assertRaises(urllib.error.HTTPError) as cm:
            urllib.request.urlopen(r)
        self.assertEqual(cm.exception.code, 415)

    def test_local_rejects_tailscale_header(self):
        self.assertEqual(self.req("GET", "/api/maquinas", login="usuario@example.com")[0], 403)
        self.assertEqual(self.req("GET", "/api/maquinas")[0], 200)

    def test_local_host_header_must_be_loopback(self):
        self.assertEqual(self.req("GET", "/api/maquinas", headers={"Host": "evil.com"})[0], 403)
        self.assertEqual(self.req("GET", "/api/maquinas", headers={"Host": f"localhost:{self.port}"})[0], 200)

    def test_non_loopback_host_refused(self):
        with self.assertRaises(ValueError):
            server.make_server(0, self.dbp, host="0.0.0.0")

    def test_writes_need_json_content_type_and_same_origin(self):
        for port in (self.port, self.tport):
            lg = "usuario@example.com" if port == self.tport else None
            self.assertEqual(self.req("POST", "/api/serie", self.serie(), login=lg, port=port,
                                      headers={"Content-Type": "text/plain"})[0], 415)
            self.assertEqual(self.req("POST", "/api/serie", self.serie(), login=lg, port=port,
                                      headers={"Sec-Fetch-Site": "cross-site"})[0], 403)
            self.assertEqual(self.req("POST", "/api/serie", self.serie(cliente_id=f"s{port}"), login=lg, port=port,
                                      headers={"Sec-Fetch-Site": "same-origin"})[0], 200)
        self.assertEqual(self.n("series"), 3)

    def test_unexpected_errors_are_500_and_bad_content_length_400(self):
        code, body, _ = self.req("POST", "/api/serie", self.serie(cliente_id=["x"]))
        self.assertEqual(code, 400)  # a list where a scalar belongs is the client's error
        with mock.patch.object(server.academia, "maquinas", side_effect=RuntimeError("boom")), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            code, body, _ = self.req("GET", "/api/maquinas")
        self.assertEqual((code, body), (500, {"erro": "erro interno"}))
        self.assertIn("RuntimeError: boom", err.getvalue())
        for cl, esperado in (("abc", 400), ("-5", 400), ("99999999", 413)):
            c = http.client.HTTPConnection("127.0.0.1", self.port)
            c.putrequest("POST", "/api/serie")
            c.putheader("Content-Type", "application/json")
            c.putheader("Content-Length", cl)
            c.endheaders()
            self.assertEqual(c.getresponse().status, esperado, cl)
            c.close()

    def test_app_redirects_to_slash(self):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request("GET", "/app")
        r = c.getresponse()
        self.assertEqual((r.status, r.getheader("Location")), (301, "/app/"))

    def test_concurrent_first_sets_one_treino(self):
        for ids in (("a1", "a2"), ("b", "b")):
            day = "2026-12-10" if ids[0] == "a1" else "2026-12-11"
            res = []
            ts = [threading.Thread(target=lambda i=i: res.append(
                self.req("POST", "/api/serie", self.serie(data=day, cliente_id=i)))) for i in ids * 3]
            [t.start() for t in ts]
            [t.join() for t in ts]
            self.assertTrue(all(r[0] == 200 for r in res), res)
            c = db.connect(self.dbp)
            treinos = c.execute("SELECT id FROM treinos WHERE data=? AND nome='Costas'", (day,)).fetchall()
            n = c.execute("SELECT COUNT(*) FROM series WHERE treino_id=?", (treinos[0]["id"],)).fetchone()[0]
            c.close()
            self.assertEqual((len(treinos), n), (1, len(set(ids))))

    def test_saude_open(self):
        self.assertEqual(self.req("GET", "/api/saude", port=self.tport)[:2], (200, {"ok": True}))
        self.assertEqual(self.req("GET", "/api/saude")[:2], (200, {"ok": True}))

    def test_read_routes(self):
        code, body, _ = self.req("GET", "/api/treino/hoje?treino=Costas")
        self.assertEqual((code, body["treino"]), (200, "Costas"))
        self.assertEqual(self.req("GET", "/api/maquinas")[1], [{"grupo": "Costas", "exercicios": [EX]}])
        self.assertEqual(self.req("GET", "/api/exercicio/" + urllib.parse.quote(EX))[1]["exercicio"], EX)
        self.assertEqual(self.req("GET", "/api/alternativas/" + urllib.parse.quote(EX))[0], 200)
        tid = self.conn.execute("SELECT id FROM treinos").fetchone()["id"]
        self.assertEqual(self.req("GET", f"/api/fim/{tid}")[0], 200)
        self.assertEqual(self.req("GET", "/api/fim/999")[0], 400)
        self.assertEqual(self.req("GET", "/api/grupos")[1][0], "Peito")
        self.assertIn("avaliador", self.req("GET", "/api/config")[1])
        code, body, _ = self.req("GET", "/api/ficha/Novo")
        self.assertEqual((code, body["origem"]), (200, "nova"))
        self.assertEqual(self.req("POST", "/api/exercicio", {"nome": "Supino Y", "grupo": "Peito"})[:2],
                         (200, {"nome": "Supino Y"}))
        self.assertEqual(self.req("POST", "/api/exercicio", {"nome": "Supino Y", "grupo": "Peito"})[0], 400)
        code, body, _ = self.req("POST", "/api/ficha/Novo", {"exercicios": [{"exercicio": "Supino Y", "series": 2}]})
        self.assertEqual((code, body["treino"], body["tem_ficha"]), (200, "Novo", True))
        code, body, _ = self.req("POST", "/api/ficha/Outro", {"exercicios": [{"exercicio": "Fantasma"}]})
        self.assertEqual(code, 400)
        self.assertIn("não cadastrado", body["erro"])
        self.assertEqual(self.req("GET", "/api/ficha/Outro")[1]["origem"], "nova")  # nothing half-written
        code, body, _ = self.req("GET", "/api/progresso")
        self.assertEqual(code, 200)
        self.assertEqual(set(body), {"corpo", "avaliacoes", "estimativa", "recordes", "semana", "forca"})
        self.assertEqual(self.req("GET", "/api/nada")[0], 404)
        self.assertEqual(self.req("GET", "/api/dashboard")[0], 200)

    def test_trocar_and_pular(self):
        code, body, _ = self.req("POST", "/api/treino/trocar",
                                 {"treino": "Costas", "original": EX, "substituta": EX})
        self.assertEqual((code, body["exercicio"]), (200, EX))
        code, body, _ = self.req("POST", "/api/treino/pular", {"treino": "Costas", "exercicio": EX})
        self.assertEqual(code, 200)
        self.assertIn("id", body)
        self.assertEqual(self.req("POST", "/api/treino/pular", {"treino": "Costas"})[0], 400)

    def test_anexo_only_by_id(self):
        f = self.data / "foto.png"
        f.write_bytes(b"\x89PNGdata")
        aid = attachments.store(self.conn, str(f), "teste")
        self.conn.commit()
        code, body, resp = self.req("GET", f"/api/anexo/{aid}", raw=True)
        self.assertEqual((code, body), (200, b"\x89PNGdata"))
        self.assertEqual(resp.headers["Content-Type"], "image/png")
        self.assertEqual(self.req("GET", "/api/anexo/999")[0], 404)
        self.assertEqual(self.req("GET", "/api/anexo/../../etc/passwd")[0], 404)
        self.assertEqual(self.req("GET", "/api/anexo/abc")[0], 404)

    def test_app_static(self):
        code, body, resp = self.req("GET", "/app/", raw=True)
        self.assertEqual(code, 200)
        self.assertIn("text/html", resp.headers["Content-Type"])
        self.assertEqual(self.req("GET", "/app/index.html", raw=True)[0], 200)
        self.assertEqual(self.req("GET", "/app/nao-existe.js")[0], 404)

    def test_app_static_cannot_escape_dir(self):
        for path in ("/app/../../etc/passwd", "/app/%2e%2e/%2e%2e/etc/passwd", "/app/..%2f..%2fetc/passwd",
                     "/app//etc/passwd", "/app/../index.html"):
            c = http.client.HTTPConnection("127.0.0.1", self.port)
            c.request("GET", path)
            r = c.getresponse()
            body = r.read()
            self.assertEqual(r.status, 404, path)
            self.assertNotIn(b"root:", body)
            c.close()

    def test_sw_scope_header_and_mime(self):
        d = Path(tempfile.mkdtemp())
        (d / "sw.js").write_text("//sw")
        (d / "m.webmanifest").write_text("{}")
        with mock.patch.object(server, "APP_DIR", d):
            _, _, resp = self.req("GET", "/app/sw.js", raw=True)
            self.assertEqual(resp.headers["Service-Worker-Allowed"], "/app/")
            self.assertIn("javascript", resp.headers["Content-Type"])
            _, _, resp = self.req("GET", "/app/m.webmanifest", raw=True)
            self.assertIn("manifest+json", resp.headers["Content-Type"])
            self.assertIsNone(resp.headers["Service-Worker-Allowed"])


if __name__ == "__main__":
    unittest.main()
