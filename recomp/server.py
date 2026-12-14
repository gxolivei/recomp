"""Local server: the dashboard, the gym app API (reads and writes) and the PWA files.

Two loopback listeners, told apart by socket and not by headers:
- local (8765): the PC browser. Host must be localhost/127.0.0.1 (DNS rebinding); a request carrying
  Tailscale-User-Login does not belong here and is refused.
- tailnet (8766): the only `tailscale serve` target. Tailscale-User-Login is always required and must be
  the login in data/academia.json (missing file: refused). /api/saude is open.
Every write is serialized by one lock and runs in a BEGIN IMMEDIATE transaction.
"""
import json
import mimetypes
import sys
import threading
import traceback
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

import uuid

from recomp import config, academia, chat, dashboard, dates, db, records

INDEX = db.ROOT / "web" / "index.html"
APP = db.ROOT / "web" / "app.js"
APP_DIR = db.ROOT / "web" / "app"
MIMES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
         ".png": "image/png", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json",
         ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".pdf": "application/pdf"}


def _academia(chave: str) -> str | None:
    try:
        return json.loads((db.data_dir() / "academia.json").read_text()).get(chave) or None
    except (OSError, ValueError, AttributeError):
        return None


def load_login() -> str | None:
    return _academia("login")


def load_host() -> str | None:
    """The machine's ts.net name, as the phone reaches it through tailscale serve."""
    return _academia("host")


def _mime(path) -> str:
    ext = Path(path).suffix.lower()
    return MIMES.get(ext) or mimetypes.types_map.get(ext) or "application/octet-stream"


DB_LOCK = threading.Lock()
MAX_BODY = 65536
MAX_UPLOAD = 15 * 1024 * 1024
EXT_UPLOAD = {".jpg", ".jpeg", ".png", ".heic", ".webp", ".pdf"}
EXT_DO_TIPO = {"image/jpeg": ".jpg", "image/png": ".png", "image/heic": ".heic", "image/heif": ".heic",
               "image/webp": ".webp", "application/pdf": ".pdf"}
LOOPBACK = ("127.0.0.1", "localhost")


class NotFound(Exception):
    pass


class TooLarge(Exception):
    pass


def make_server(porta: int = 8765, db_path: str | None = None, host: str = "127.0.0.1",
                modo: str = "local") -> ThreadingHTTPServer:
    if host not in LOOPBACK:
        raise ValueError(f"só loopback é permitido (recebido {host!r}); use tailscale serve para o celular")
    if modo not in ("local", "tailnet"):
        raise ValueError(f"modo deve ser local ou tailnet: {modo!r}")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body: bytes, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False, default=str).encode(), "application/json; charset=utf-8")

        def _barrar(self, metodo, path):
            """None when the request may proceed, else (status, message)."""
            login = self.headers.get("Tailscale-User-Login")
            if modo == "tailnet":
                if path != "/api/saude":
                    esperado = load_login()
                    host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
                    if login is None or esperado is None or login != esperado:
                        return 403, "acesso negado"
                    if load_host() is None or host != load_host():  # DNS rebinding with a forged header
                        return 403, "acesso negado"
            else:
                if login is not None:
                    return 403, "acesso negado"
                porta_real = self.server.server_address[1]
                if self.headers.get("Host") not in (f"localhost:{porta_real}", f"127.0.0.1:{porta_real}"):
                    return 403, "acesso negado"
            if metodo != "GET":
                if self.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
                    return 403, "acesso negado"
                tipo = (self.headers.get("Content-Type") or "").lower()
                if path == "/api/upload":
                    if not (tipo.startswith("image/") or tipo.startswith("application/pdf")):
                        self.close_connection = True
                        return 415, "Content-Type deve ser imagem ou PDF"
                elif not tipo.startswith("application/json"):
                    return 415, "Content-Type deve ser application/json"
            return None

        def _body(self) -> dict:
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise records.ValidationError("Content-Length inválido") from None
            if n < 0:
                raise records.ValidationError("Content-Length inválido")
            if n > MAX_BODY:
                raise TooLarge
            if n == 0:
                return {}
            try:
                body = json.loads(self.rfile.read(n))
            except ValueError:
                raise records.ValidationError("corpo deve ser JSON") from None
            if not isinstance(body, dict):
                raise records.ValidationError("corpo deve ser um objeto JSON")
            return body

        def _dispatch(self, metodo):
            try:
                self._tratar(metodo)
            except Exception:
                traceback.print_exc(file=sys.stderr)
                try:
                    self._json(500, {"erro": "erro interno"})
                except OSError:
                    pass

        def _tratar(self, metodo):
            url = urlparse(self.path)
            barrado = self._barrar(metodo, url.path)
            if barrado:
                return self._json(barrado[0], {"erro": barrado[1]})
            try:
                if metodo == "GET":
                    if url.path in ("/", "/index.html"):
                        return self._send(200, INDEX.read_bytes(), "text/html; charset=utf-8")
                    if url.path == "/app.js":
                        return self._send(200, APP.read_bytes(), "text/javascript; charset=utf-8")
                    if url.path == "/api/dashboard":
                        return self._dashboard(url)
                    if url.path == "/app":
                        self.send_response(301)
                        self.send_header("Location", "/app/")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    if url.path.startswith("/app/"):
                        return self._static(url.path[5:])
                if metodo == "POST" and url.path == "/api/upload":
                    return self._upload()
                if metodo == "POST" and url.path == "/api/chat":
                    return self._chat(self._body())
                body = self._body() if metodo in ("POST", "PATCH") else {}
                out = self._com_conexao(metodo, url, body)
            except NotFound:
                return self._json(404, {"erro": "não encontrado"})
            except TooLarge:
                return self._json(413, {"erro": "corpo grande demais"})
            except records.ValidationError as e:
                return self._json(400, {"erro": str(e)})
            if isinstance(out, tuple):  # (bytes, content-type) for attachments
                return self._send(200, *out)
            self._json(200, out)

        def _upload(self):
            """Raw body saved as data/uploads/<day>/<uuid><ext>; the client name only suggests the extension."""
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise records.ValidationError("Content-Length inválido") from None
            if n <= 0:
                raise records.ValidationError("corpo vazio")
            if n > MAX_UPLOAD:
                self.close_connection = True
                raise TooLarge
            ext = Path(self.headers.get("X-Nome") or "").suffix.lower()
            if ext not in EXT_UPLOAD:
                tipo = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                ext = EXT_DO_TIPO.get(tipo)
                if ext is None:
                    self.close_connection = True
                    return self._json(415, {"erro": "tipo de arquivo não suportado"})
            dados = self.rfile.read(n)
            pasta = db.data_dir() / "uploads" / dates.today()
            pasta.mkdir(parents=True, exist_ok=True)
            destino = pasta / f"{uuid.uuid4().hex}{ext}"
            destino.write_bytes(dados)
            self._json(200, {"caminho": str(destino.resolve())})

        def _chat(self, body):
            mensagem, anexos = body.get("mensagem"), body.get("anexos") or []
            if not isinstance(mensagem, str) or not mensagem.strip():
                raise records.ValidationError("mensagem é obrigatória")
            if not isinstance(anexos, list) or not all(isinstance(a, str) for a in anexos):
                raise records.ValidationError("anexos deve ser uma lista de caminhos")
            base = (db.data_dir() / "uploads").resolve()
            for a in anexos:
                f = Path(a).resolve()
                if not f.is_relative_to(base) or not f.is_file():
                    raise records.ValidationError("anexo inválido: envie por /api/upload")
            hoje = dates.today()
            # context first, lock released: the child writes the database from another process
            plano = self._transacao(lambda conn: academia.plano_hoje(conn, hoje))
            contexto = chat.contexto_do_treino(plano.get("treino"), plano.get("treino_id"))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            eventos = chat.conversar(mensagem, anexos, hoje, contexto)
            vivo = True
            try:
                for ev in eventos:  # after a disconnect keep draining: the turn finishes and the session is saved
                    if vivo:
                        try:
                            self.wfile.write(b"data: " + json.dumps(ev, ensure_ascii=False).encode() + b"\n\n")
                            self.wfile.flush()
                        except OSError:
                            vivo = False
            finally:
                eventos.close()

        def _com_conexao(self, metodo, url, body):
            return self._transacao(lambda conn: self._rota(conn, metodo, url, body))

        @staticmethod
        def _transacao(fn):
            """Every request that opens the database: one at a time, one transaction (a failed write leaves
            nothing behind; reads may materialize rows). BEGIN IMMEDIATE guards against other processes."""
            with DB_LOCK:
                conn = db.connect(db_path)
                try:
                    with conn:
                        conn.execute("BEGIN IMMEDIATE")
                        return fn(conn)
                finally:
                    conn.close()

        def _rota(self, conn, metodo, url, body):
            p, hoje = url.path, dates.today()
            q = parse_qs(url.query)
            partes = [unquote(x) for x in p.split("/")[1:]]
            if partes[:1] != ["api"]:
                raise NotFound
            rota = partes[1:]
            if metodo == "GET":
                if rota == ["saude"]:
                    return {"ok": True}
                if rota == ["treino", "hoje"]:
                    return academia.plano_hoje(conn, hoje, q.get("treino", [None])[0])
                if rota == ["maquinas"]:
                    return academia.maquinas(conn)
                if len(rota) == 2 and rota[0] == "alternativas":
                    return academia.alternativas(conn, hoje, rota[1], q.get("treino", [None])[0])
                if len(rota) == 2 and rota[0] == "exercicio":
                    return academia.historico(conn, rota[1], hoje, q.get("treino", [None])[0])
                if rota == ["config"]:
                    return {"avaliador": config.carregar()["avaliador"]}
                if rota == ["grupos"]:
                    return list(records.GRUPOS)
                if len(rota) == 2 and rota[0] == "ficha":
                    return academia.ficha_para_editar(conn, hoje, rota[1])
                if rota == ["treinos"]:
                    return academia.treinos(conn, hoje)
                if rota == ["progresso"]:
                    return academia.progresso(conn, hoje)
                if len(rota) == 2 and rota[0] == "fim" and rota[1].isdigit():
                    return academia.fim_treino(conn, int(rota[1]), hoje)
                if len(rota) == 2 and rota[0] == "anexo" and rota[1].isdigit():
                    row = conn.execute("SELECT caminho FROM anexos WHERE id=?", (int(rota[1]),)).fetchone()
                    f = Path(row["caminho"]).resolve() if row else None
                    if f is None or not f.is_file() or not f.is_relative_to((db.data_dir() / "originais").resolve()):
                        raise NotFound
                    return f.read_bytes(), _mime(f)
                raise NotFound
            if metodo == "POST" and rota == ["serie"]:
                nome = body.get("nome")
                day = body.get("data") or hoje
                sid = records.add(conn, "serie", {**body, "data": day} if nome else body)
                if not nome:
                    nome = self._nome_do_treino(conn, sid)
                conn.commit()  # the set is saved before the plan is built: a failing plan must not lose it
                try:
                    plano = academia.plano_hoje(conn, hoje, nome)
                except Exception:
                    conn.rollback()
                    traceback.print_exc(file=sys.stderr)
                    plano = None  # the app reloads the plan with GET /api/treino/hoje
                return {"id": sid, "plano": plano}
            if metodo == "POST" and len(rota) == 2 and rota[0] == "ficha":
                exs = body.get("exercicios")
                if not isinstance(exs, list):
                    raise records.ValidationError("envie exercicios: [{exercicio, series, carga_kg}]")
                academia.salvar_ficha(conn, rota[1], exs, novo=bool(body.get("novo")))
                return academia.plano_hoje(conn, hoje, " ".join(rota[1].split()))
            if metodo == "POST" and rota == ["exercicio"]:
                return {"nome": records.add(conn, "exercicio", {k: body[k] for k in ("nome", "grupo", "passo_kg")
                                                                if body.get(k) not in (None, "")})}
            if metodo == "POST" and rota == ["treino", "trocar"]:
                return academia.trocar(conn, hoje, *(self._req(body, k) for k in ("treino", "original", "substituta")))
            if metodo == "POST" and rota == ["treino", "pular"]:
                return {"id": academia.pular(conn, hoje, self._req(body, "treino"), self._req(body, "exercicio"))}
            if metodo == "PATCH" and len(rota) == 2 and rota[0] == "tecnica":
                # the app only chooses the cadence; the rest of the card is written by Claude
                if set(body) != {"cadencia"}:
                    raise records.ValidationError("o app só altera a cadência da técnica")
                records.edit(conn, "tecnica", rota[1], body)
                return academia.historico(conn, rota[1], hoje, q.get("treino", [None])[0])
            if metodo in ("PATCH", "DELETE") and len(rota) == 2 and rota[0] == "serie" and rota[1].isdigit():
                sid = int(rota[1])
                nome = self._nome_do_treino(conn, sid)
                if metodo == "PATCH":
                    records.edit(conn, "serie", sid, body)
                else:
                    records.remove(conn, "serie", sid)
                return {"plano": academia.plano_hoje(conn, hoje, nome)}
            raise NotFound

        @staticmethod
        def _req(body, campo):
            if not body.get(campo):
                raise records.ValidationError(f"{campo} é obrigatório")
            return body[campo]

        @staticmethod
        def _nome_do_treino(conn, sid):
            row = conn.execute("SELECT t.nome FROM series s JOIN treinos t ON t.id=s.treino_id WHERE s.id=?",
                               (sid,)).fetchone()
            if row is None:
                raise records.ValidationError(f"serie {sid} não existe")
            return row["nome"]

        def _static(self, rel):
            rel = unquote(rel).lstrip("/") or "index.html"
            try:
                base = APP_DIR.resolve()
                f = (base / rel).resolve()
            except (OSError, ValueError):
                raise NotFound from None
            if not f.is_relative_to(base) or not f.is_file():
                raise NotFound
            dados = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", _mime(f))
            self.send_header("Cache-Control", "no-store")
            if f.name == "sw.js":
                self.send_header("Service-Worker-Allowed", "/app/")
            self.end_headers()
            self.wfile.write(dados)

        def _dashboard(self, url):
            try:
                periodo = int(parse_qs(url.query).get("periodo", ["30"])[0])
                if periodo not in dashboard.PERIODOS:
                    raise ValueError
            except ValueError:
                return self._json(400, {"erro": f"periodo deve ser um de {dashboard.PERIODOS}"})
            self._json(200, self._transacao(lambda conn: dashboard.payload(conn, dates.today(), periodo)))

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_PATCH(self):
            self._dispatch("PATCH")

        def do_DELETE(self):
            self._dispatch("DELETE")

    return ThreadingHTTPServer((host, porta), Handler)


def serve(porta: int = 8765, db_path: str | None = None, porta_tailnet: int = 8766) -> None:
    local = make_server(porta, db_path, modo="local")
    tailnet = make_server(porta_tailnet, db_path, modo="tailnet")
    threading.Thread(target=tailnet.serve_forever, daemon=True).start()
    print(f"Dashboard em http://localhost:{local.server_address[1]}  (Ctrl+C para parar)\n"
          f"Celular (alvo do tailscale serve): http://127.0.0.1:{tailnet.server_address[1]}",
          flush=True)
    try:
        local.serve_forever()
    except KeyboardInterrupt:
        pass
