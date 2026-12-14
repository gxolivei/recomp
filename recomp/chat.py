"""Bridge from the gym app chat to Claude Code running headless (`claude -p ... stream-json`).

The child records data through `python3 -m recomp` in its own process, so nothing here touches the database.
One chat at a time (process-wide lock); the session id is kept per day so a day is one conversation.
"""
import json
import os
import shlex
import signal
import subprocess
import threading
from typing import Iterator

from recomp import db

CLAUDE_BIN = os.environ.get("RECOMP_CLAUDE_BIN", "claude")
TIMEOUT = 300
REGISTRO = ("python3 -m recomp add", "python3 -m recomp edit", "python3 -m recomp rm")
LOCK = threading.Lock()


def contexto_do_treino(nome: str | None, treino_id: int | None) -> str:
    treino = f"{nome} (id {treino_id})" if nome else "nenhum"
    return (f"Mensagem do app de academia no iPhone. Treino de hoje: {treino}. Responda curto, na língua em que o usuário escreve. "
            "Registre só via python3 -m recomp. Notas de máquina vão em `add nota`.")


def comando(mensagem: str, sessao: str | None, contexto: str, anexos: list[str]) -> list[str]:
    prompt = "\n".join([mensagem, *(f"Anexo: {a}" for a in anexos)])
    binario = os.environ.get("RECOMP_CLAUDE_BIN", CLAUDE_BIN)
    escrita = f"Write(/{(db.data_dir().resolve() / 'uploads').as_posix()}/**)"  # "//abs" = absolute path rule
    argv = [*shlex.split(binario), "-p", "--output-format", "stream-json", "--verbose",
            "--restricted", "--tools", "Bash,Read,Write", "--strict-mcp-config", "--permission-mode", "dontAsk",
            "--append-system-prompt", contexto, "--allowedTools", "Bash(python3 -m recomp:*)", "Read", escrita]
    if sessao:
        argv += ["--resume", sessao]
    return [*argv, "--", prompt]  # "--" last: a message like "--version" must stay a prompt


def _arquivo_sessao():
    return db.data_dir() / "chat_sessao.json"


def _sessao_de(hoje: str) -> str | None:
    try:
        d = json.loads(_arquivo_sessao().read_text())
        return d["sessao"] if d.get("data") == hoje else None
    except (OSError, ValueError, KeyError, AttributeError):
        return None


def _guardar(hoje: str, sessao: str | None) -> None:
    arq = _arquivo_sessao()
    if sessao is None:
        arq.unlink(missing_ok=True)
        return
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps({"data": hoje, "sessao": sessao}))
    tmp.replace(arq)


def _eventos(linha: str) -> Iterator[dict]:
    try:
        obj = json.loads(linha)
    except ValueError:
        return
    if not isinstance(obj, dict) or obj.get("type") != "assistant":
        return
    conteudo = (obj.get("message") or {}).get("content")
    for bloco in conteudo if isinstance(conteudo, list) else []:
        if not isinstance(bloco, dict):
            continue
        if bloco.get("type") == "text" and bloco.get("text"):
            yield {"tipo": "texto", "texto": bloco["text"]}
        elif bloco.get("type") == "tool_use" and bloco.get("name") == "Bash":
            cmd = str((bloco.get("input") or {}).get("command") or "").strip()
            if cmd.startswith(REGISTRO):
                yield {"tipo": "registro", "comando": cmd}


def _matar_grupo(proc) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        proc.kill()


def conversar(mensagem: str, anexos: list[str], hoje: str, contexto: str = "") -> Iterator[dict]:
    if not LOCK.acquire(blocking=False):
        yield {"tipo": "ocupado"}
        return
    proc = None
    try:
        retomada = _sessao_de(hoje)
        proc = subprocess.Popen(comando(mensagem, retomada, contexto, anexos), cwd=db.ROOT,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding="utf-8", errors="replace", start_new_session=True)
        estourou = threading.Event()

        def matar():
            estourou.set()
            _matar_grupo(proc)

        timer = threading.Timer(TIMEOUT, matar)
        timer.start()
        err: list[str] = []
        leitor = threading.Thread(target=lambda: err.extend(proc.stderr.read().splitlines()), daemon=True)
        leitor.start()
        sessao, falhou = None, None
        try:
            for linha in proc.stdout:
                try:
                    obj = json.loads(linha)
                except ValueError:
                    continue
                if isinstance(obj, dict) and obj.get("session_id"):
                    sessao = obj["session_id"]
                if isinstance(obj, dict) and obj.get("type") == "result" and obj.get("is_error"):
                    falhou = str(obj.get("result") or "erro do Claude")
                yield from _eventos(linha)
            proc.wait()
        finally:
            timer.cancel()
            leitor.join(2)
            proc.stdout.close()
            proc.stderr.close()
        if estourou.is_set():
            yield {"tipo": "erro", "erro": "tempo esgotado"}
        elif proc.returncode != 0 or falhou:
            if retomada:  # a dead session would fail every message of the day
                _guardar(hoje, None)
            ultima = next((x for x in reversed(err) if x.strip()), "")
            yield {"tipo": "erro", "erro": ultima or falhou or f"claude saiu com código {proc.returncode}"}
        else:
            if sessao:
                _guardar(hoje, sessao)
            yield {"tipo": "fim", "sessao": sessao}
    except OSError as e:
        yield {"tipo": "erro", "erro": f"não consegui iniciar o claude: {e}"}
    finally:
        if proc is not None and proc.poll() is None:  # generator closed early
            _matar_grupo(proc)
            proc.wait()
        LOCK.release()
