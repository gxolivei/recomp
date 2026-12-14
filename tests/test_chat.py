import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from recomp import chat, db, server
from tests.helpers import temp_conn

FAKE = f"python3 {Path(__file__).with_name('fake_claude.py').resolve()}"


class ChatTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        self.data = Path(os.environ["RECOMP_DATA"])
        self.log = self.data / "argv.log"
        p = mock.patch.dict(os.environ, {"RECOMP_CLAUDE_BIN": FAKE, "FAKE_CLAUDE_LOG": str(self.log)})
        p.start()
        self.addCleanup(p.stop)

    def test_command_has_only_allowed_tools(self):
        argv = chat.comando("oi", None, "ctx", ["/x/a.jpg"])
        escrita = f"Write(/{(self.data.resolve() / 'uploads').as_posix()}/**)"
        self.assertTrue(escrita.startswith("Write(//"))
        i = argv.index("--allowedTools")
        self.assertEqual(argv[i + 1:i + 4], ["Bash(python3 -m recomp:*)", "Read", escrita])
        self.assertIn("--restricted", argv)
        self.assertEqual(argv[argv.index("--tools") + 1], "Bash,Read,Write")
        self.assertIn("--strict-mcp-config", argv)
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
        self.assertEqual(argv[-2:], ["--", "oi\nAnexo: /x/a.jpg"])
        self.assertEqual(argv[argv.index("--append-system-prompt") + 1], "ctx")
        self.assertNotIn("--resume", argv)
        com = chat.comando("oi", "s1", "ctx", [])
        self.assertEqual(com[-4:-2], ["--resume", "s1"])
        self.assertEqual(com[-2], "--")

    def test_dash_message_is_after_terminator(self):
        argv = chat.comando("--version", "s1", "ctx", [])
        self.assertEqual(argv[-2:], ["--", "--version"])
        self.assertEqual(argv.count("--version"), 1)

    def test_client_disconnect_still_completes_turn_and_frees_lock(self):
        with mock.patch.dict(os.environ, {"FAKE_CLAUDE_SLEEP": "0.5"}):
            ev = chat.conversar("a", [], "2026-12-13")
            next(ev)
            # server-side drain after a dead socket: keep consuming without writing
            rest = list(ev)
        self.assertEqual(rest[-1]["tipo"], "fim")
        self.assertEqual(json.loads((self.data / "chat_sessao.json").read_text())["sessao"], rest[-1]["sessao"])
        self.assertEqual(list(chat.conversar("b", [], "2026-12-13"))[-1]["tipo"], "fim")

    def test_stream_events_from_fake_claude(self):
        ev = list(chat.conversar("fiz 10", [], "2026-12-13", "ctx"))
        self.assertEqual([e["tipo"] for e in ev], ["texto", "registro", "fim"])
        self.assertEqual(ev[0]["texto"], "Registrei a série.")
        self.assertTrue(ev[1]["comando"].startswith("python3 -m recomp add serie"))
        self.assertTrue(ev[2]["sessao"].startswith("sess-"))

    def test_session_resumed_same_day_not_next_day(self):
        a = list(chat.conversar("a", [], "2026-12-13"))[-1]["sessao"]
        b = list(chat.conversar("b", [], "2026-12-13"))[-1]["sessao"]
        c = list(chat.conversar("c", [], "2026-12-14"))[-1]["sessao"]
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        calls = [json.loads(x) for x in self.log.read_text().splitlines()]
        self.assertNotIn("--resume", calls[0])
        self.assertEqual(calls[1][calls[1].index("--resume") + 1], a)
        self.assertNotIn("--resume", calls[2])

    def test_second_concurrent_chat_gets_ocupado(self):
        with mock.patch.dict(os.environ, {"FAKE_CLAUDE_SLEEP": "1"}):
            first = chat.conversar("a", [], "2026-12-13")
            self.assertEqual(next(first)["tipo"], "texto")
            self.assertEqual(list(chat.conversar("b", [], "2026-12-13")), [{"tipo": "ocupado"}])
            first.close()
        self.assertEqual(list(chat.conversar("c", [], "2026-12-13"))[-1]["tipo"], "fim")

    def test_nonzero_exit_gives_erro_with_last_stderr_line(self):
        with mock.patch.dict(os.environ, {"FAKE_CLAUDE_FAIL": "1"}):
            ev = list(chat.conversar("a", [], "2026-12-13"))
        self.assertEqual(ev, [{"tipo": "erro", "erro": "boom: sessão inválida"}])

    def test_timeout_kills_child(self):
        with mock.patch.dict(os.environ, {"FAKE_CLAUDE_SLEEP": "30"}), mock.patch.object(chat, "TIMEOUT", 0.5):
            t = time.time()
            ev = list(chat.conversar("a", [], "2026-12-13"))
        self.assertLess(time.time() - t, 10)
        self.assertEqual(ev[-1], {"tipo": "erro", "erro": "tempo esgotado"})


class ChatHttpTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        self.data = Path(os.environ["RECOMP_DATA"])
        self.dbp = str(self.data / "test.db")
        p = mock.patch.dict(os.environ, {"RECOMP_CLAUDE_BIN": FAKE, "FAKE_CLAUDE_LOG": str(self.data / "argv.log")})
        p.start()
        self.addCleanup(p.stop)
        srv = server.make_server(0, self.dbp, modo="local")
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.port = srv.server_address[1]

    def post(self, path, data, ctype, headers=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method="POST",
                                   headers={"Content-Type": ctype, **(headers or {})})
        try:
            with urllib.request.urlopen(r) as resp:
                return resp.status, resp.read(), resp
        except urllib.error.HTTPError as e:
            return e.code, e.read(), e

    def upload(self, data=b"\xff\xd8jpg", ctype="image/jpeg", nome="../../etc/x.HEIC"):
        return self.post("/api/upload", data, ctype, {"X-Nome": nome})

    def test_upload_saved_under_data_uploads(self):
        code, body, _ = self.upload()
        self.assertEqual(code, 200)
        caminho = Path(json.loads(body)["caminho"])
        self.assertTrue(caminho.is_relative_to((self.data / "uploads").resolve()))
        self.assertEqual(caminho.suffix, ".heic")
        self.assertEqual(caminho.read_bytes(), b"\xff\xd8jpg")

    def test_upload_extension_from_content_type_and_rejections(self):
        code, body, _ = self.upload(ctype="image/png", nome="semextensao")
        self.assertEqual(Path(json.loads(body)["caminho"]).suffix, ".png")
        self.assertEqual(self.upload(ctype="text/html")[0], 415)
        self.assertEqual(self.upload(ctype="image/gif", nome="x.exe")[0], 415)
        with mock.patch.object(server, "MAX_UPLOAD", 10):
            self.assertEqual(self.upload(data=b"x" * 11)[0], 413)

    def test_chat_streams_sse(self):
        caminho = json.loads(self.upload()[1])["caminho"]
        code, body, resp = self.post("/api/chat", json.dumps({"mensagem": "fiz 10", "anexos": [caminho]}).encode(),
                                     "application/json")
        self.assertEqual(code, 200)
        self.assertEqual(resp.headers["Content-Type"], "text/event-stream")
        self.assertIsNone(resp.headers["Content-Length"])
        eventos = [json.loads(b[6:]) for b in body.decode().split("\n\n") if b]
        self.assertEqual([e["tipo"] for e in eventos], ["texto", "registro", "fim"])
        argv = json.loads((self.data / "argv.log").read_text().splitlines()[0])
        self.assertIn(f"Anexo: {caminho}", argv[-1])
        self.assertIn("Treino de hoje", argv[argv.index("--append-system-prompt") + 1])

    def test_http_client_disconnect_turn_still_finishes(self):
        import http.client
        with mock.patch.dict(os.environ, {"FAKE_CLAUDE_SLEEP": "1"}):
            c = http.client.HTTPConnection("127.0.0.1", self.port)
            c.request("POST", "/api/chat", json.dumps({"mensagem": "x"}), {"Content-Type": "application/json"})
            r = c.getresponse()
            r.fp.readline()
            c.close()
            sess = self.data / "chat_sessao.json"
            for _ in range(80):
                if sess.exists():
                    break
                time.sleep(0.1)
            self.assertTrue(sess.exists())
            for _ in range(50):
                if not chat.LOCK.locked():
                    break
                time.sleep(0.1)
            self.assertFalse(chat.LOCK.locked())

    def test_chat_rejects_bad_input(self):
        def chat_(obj):
            return self.post("/api/chat", json.dumps(obj).encode(), "application/json")[0]
        self.assertEqual(chat_({"mensagem": "x", "anexos": ["/etc/passwd"]}), 400)
        self.assertEqual(chat_({"mensagem": "x", "anexos": [str(self.data / "uploads" / ".." / "test.db")]}), 400)
        self.assertEqual(chat_({"mensagem": "", "anexos": []}), 400)
        self.assertEqual(chat_({"mensagem": "x", "anexos": "a"}), 400)
        self.assertEqual(self.post("/api/chat", b"{}", "text/plain")[0], 415)
