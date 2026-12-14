"""Default routine: fixed items count as eaten unless skipped for that day."""
from recomp import dates, records


def _has_workout(conn, data: str) -> bool:
    return conn.execute("SELECT 1 FROM treinos WHERE data=? LIMIT 1", (data,)).fetchone() is not None


def ensure_routine(conn, data: str) -> list[int]:
    """Materialize the active routine for `data`; idempotent. Returns new refeicoes ids."""
    if data > dates.today():
        return []
    trained = _has_workout(conn, data)
    new = []
    for r in conn.execute("SELECT * FROM rotina WHERE ativo=1 AND inicio<=? ORDER BY id", (data,)).fetchall():
        exists = conn.execute("SELECT id FROM refeicoes WHERE data=? AND rotina_id=?", (data, r["id"])).fetchone()
        if r["dias"] == "treino" and not trained:
            if exists:  # workout was removed after materializing
                conn.execute("DELETE FROM refeicoes WHERE id=?", (exists["id"],))
            continue
        skipped = conn.execute("SELECT 1 FROM rotina_pulos WHERE data=? AND rotina_id=?", (data, r["id"])).fetchone()
        if exists or skipped:
            continue
        new.append(records.add(conn, "refeicao", {
            "data": data, "hora": r["hora"], "refeicao": r["refeicao"], "item": r["nome"],
            "produto_id": r["produto_id"], "porcoes": r["porcoes"], "origem": "rotina",
            "rotina_id": r["id"], "confianca": "media"}))
    return new


def skip(conn, data: str, rotina_id: int) -> None:
    if conn.execute("SELECT 1 FROM rotina WHERE id=?", (rotina_id,)).fetchone() is None:
        raise records.ValidationError(f"rotina {rotina_id} não existe")
    conn.execute("INSERT OR IGNORE INTO rotina_pulos (data, rotina_id) VALUES (?,?)", (data, rotina_id))
    conn.execute("DELETE FROM refeicoes WHERE data=? AND rotina_id=?", (data, rotina_id))


def unskip(conn, data: str, rotina_id: int) -> None:
    conn.execute("DELETE FROM rotina_pulos WHERE data=? AND rotina_id=?", (data, rotina_id))
    ensure_routine(conn, data)
