import os
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = Path(__file__).with_name("schema.sql")


def data_dir() -> Path:
    """Where the database and stored originals live ($RECOMP_DATA or ./data)."""
    d = Path(os.environ.get("RECOMP_DATA") or ROOT / "data")
    d.mkdir(parents=True, exist_ok=True)
    return d


def connect(path: str | None = None) -> sqlite3.Connection:
    path = path or os.environ.get("RECOMP_DB") or str(data_dir() / "recomp.db")
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA.read_text())
    _migrate(conn)
    return conn


def _migrate(conn) -> None:
    """Add columns introduced after a database was created."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(rotina)")}
    if "inicio" not in cols:
        conn.execute("ALTER TABLE rotina ADD COLUMN inicio TEXT NOT NULL DEFAULT '0000-01-01'")
        conn.commit()
    if "passo_kg" not in {r["name"] for r in conn.execute("PRAGMA table_info(exercicios)")}:
        conn.execute("ALTER TABLE exercicios ADD COLUMN passo_kg REAL")
        conn.commit()
    if "falha" not in {r["name"] for r in conn.execute("PRAGMA table_info(series)")}:
        conn.execute("ALTER TABLE series ADD COLUMN falha INTEGER NOT NULL DEFAULT 1 CHECK (falha IN (0,1))")
        conn.commit()
    for table, col, ddl in (("series", "cliente_id", "TEXT"), ("series", "substitui", "TEXT"),
                            ("exercicios", "descanso_s", "INTEGER")):
        if col not in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
            conn.commit()
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS series_cliente ON series(cliente_id)")
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='produtos'").fetchone()[0]
    if "'carboidrato'" not in sql:
        _rebuild_produtos(conn)


def _rebuild_produtos(conn) -> None:
    """Recreate produtos from schema.sql (new columns, papel CHECK), keeping ids so every FK still resolves."""
    create = re.search(r"CREATE TABLE IF NOT EXISTS produtos \((.*?)\n\);", SCHEMA.read_text(), re.S).group(1)
    old = [r["name"] for r in conn.execute("PRAGMA table_info(produtos)")]
    conn.commit()
    conn.execute("PRAGMA foreign_keys=OFF")  # SQLite's table-rebuild procedure; no-op inside a transaction
    try:
        conn.execute("BEGIN")
        conn.execute(f"CREATE TABLE produtos_new ({create}\n)")
        new = {r["name"] for r in conn.execute("PRAGMA table_info(produtos_new)")}
        cols = ", ".join(c for c in old if c in new)
        conn.execute(f"INSERT INTO produtos_new ({cols}) SELECT {cols} FROM produtos")
        conn.execute("DROP TABLE produtos")
        conn.execute("ALTER TABLE produtos_new RENAME TO produtos")
        if conn.execute("PRAGMA foreign_key_check").fetchall():
            raise sqlite3.IntegrityError("produtos rebuild broke a foreign key")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")
