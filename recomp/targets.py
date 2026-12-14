"""Dated targets and adjustment proposals (Claude proposes, the user confirms)."""
from recomp import dates
from recomp.body import avg7
from recomp.training import strength

COLS = ("kcal_min", "kcal_max", "prot_min", "prot_max", "gord_min", "sono_h")
STEP = 150
COOLDOWN_DAYS = 14


def target_for(conn, data: str) -> dict | None:
    r = conn.execute("SELECT * FROM metas WHERE vigente_desde<=? ORDER BY vigente_desde DESC LIMIT 1", (data,)).fetchone()
    return dict(r) if r else None


def pending(conn) -> dict | None:
    r = conn.execute("SELECT * FROM propostas_meta WHERE status='pendente' ORDER BY id DESC LIMIT 1").fetchone()
    return dict(r) if r else None


def _rule(conn, hoje: str) -> tuple[str, int, str] | None:
    now, wk, two = avg7(conn, hoje), avg7(conn, dates.shift(hoje, -7)), avg7(conn, dates.shift(hoje, -14))
    ex = [s for s in strength(conn, dates.shift(hoje, -21), hoje) if s["delta_pct"] is not None]
    if now is not None and wk is not None and now - wk < -0.7:
        return ("R1_perda_rapida", STEP,
                f"Média de peso caiu {wk - now:.1f} kg em 7 dias (limite 0,7). Risco de perder massa magra.")
    if ex and sum(s["delta_pct"] < 0 for s in ex) > len(ex) / 2:
        return ("R2_forca_caindo", STEP,
                f"Força caiu em {sum(s['delta_pct'] < 0 for s in ex)} de {len(ex)} exercícios nas últimas 3 semanas.")
    if now is not None and two is not None and abs(now - two) < 0.2 and ex and not any(s["delta_pct"] > 0 for s in ex):
        return ("R3_estagnado", -STEP, "Peso parado há 2 semanas sem ganho de força.")
    return None


def evaluate(conn, hoje: str) -> int | None:
    """Create at most one pending proposal; respects a cooldown after the last target change."""
    cur = target_for(conn, hoje)
    if cur is None or pending(conn) is not None:
        return None
    if cur["vigente_desde"] > dates.shift(hoje, -COOLDOWN_DAYS):
        return None
    r = _rule(conn, hoje)
    if r is None:
        return None
    regra, delta, motivo = r
    vals = {c: cur[c] for c in COLS}
    vals["kcal_min"] = (vals["kcal_min"] or 0) + delta
    vals["kcal_max"] = (vals["kcal_max"] or 0) + delta
    cols = ("criada_em", "regra", "motivo", *COLS)
    c = conn.execute(f"INSERT INTO propostas_meta ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                     (hoje, regra, motivo, *(vals[c] for c in COLS)))
    return c.lastrowid


def decide(conn, proposta_id: int, aceitar: bool, hoje: str) -> None:
    from recomp.records import ValidationError
    p = conn.execute("SELECT * FROM propostas_meta WHERE id=? AND status='pendente'", (proposta_id,)).fetchone()
    if p is None:
        raise ValidationError(f"proposta {proposta_id} não está pendente")
    if aceitar:
        conn.execute("DELETE FROM metas WHERE vigente_desde=?", (hoje,))
        conn.execute(f"INSERT INTO metas (vigente_desde, motivo, {', '.join(COLS)}) VALUES (?, ?, {', '.join('?' * len(COLS))})",
                     (hoje, f"{p['regra']}: {p['motivo']}", *(p[c] for c in COLS)))
    conn.execute("UPDATE propostas_meta SET status=?, decidida_em=? WHERE id=?",
                 ("aceita" if aceitar else "recusada", hoje, proposta_id))
