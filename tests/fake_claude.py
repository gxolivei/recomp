"""Stand-in for `claude -p ... --output-format stream-json --verbose` (tests never run the real binary)."""
import json
import os
import sys
import time
import uuid

argv = sys.argv[1:]
if os.environ.get("FAKE_CLAUDE_LOG"):
    with open(os.environ["FAKE_CLAUDE_LOG"], "a") as f:
        f.write(json.dumps(argv) + "\n")
if os.environ.get("FAKE_CLAUDE_FAIL"):
    print("boom: sessão inválida", file=sys.stderr)
    sys.exit(1)
sessao = argv[argv.index("--resume") + 1] if "--resume" in argv else "sess-" + uuid.uuid4().hex[:8]


def emit(obj):
    print(json.dumps(obj), flush=True)


emit({"type": "system", "subtype": "init", "session_id": sessao})
emit({"type": "assistant", "message": {"content": [{"type": "text", "text": "Registrei a série."}]}})
if os.environ.get("FAKE_CLAUDE_SLEEP"):
    time.sleep(float(os.environ["FAKE_CLAUDE_SLEEP"]))
emit({"type": "assistant", "message": {"content": [
    {"type": "tool_use", "name": "Bash", "input": {"command": "python3 -m recomp add serie '{\"reps\": 10}'"}},
    {"type": "tool_use", "name": "Bash", "input": {"command": "python3 -m recomp list serie"}}]}})
emit({"type": "result", "subtype": "success", "session_id": sessao, "is_error": False, "result": "ok"})
