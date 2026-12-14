import hashlib
import shutil
from pathlib import Path

from recomp import dates, db


def store(conn, src: str, kind: str) -> int:
    """Copy an original file into data/originais (deduplicated by sha256)."""
    p = Path(src)
    if not p.is_file():
        from recomp.records import ValidationError
        raise ValidationError(f"anexo não encontrado: {src}")
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    row = conn.execute("SELECT id FROM anexos WHERE sha256=?", (sha,)).fetchone()
    if row:
        return row["id"]
    dest = db.data_dir() / "originais" / sha[:2] / f"{sha}{p.suffix.lower()}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(p, dest)
    cur = conn.execute(
        "INSERT INTO anexos (sha256, caminho, nome_original, tipo, criado_em) VALUES (?,?,?,?,?)",
        (sha, str(dest), p.name, kind, dates.now_iso()))
    return cur.lastrowid
