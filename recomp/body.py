"""Body series: weigh-ins with 7-day average, sleep, protein per kg."""
from recomp import dates
from recomp.food import day_totals, is_food_day


def weighins(conn, ini: str, fim: str) -> dict[str, float]:
    """Every weigh-in in [ini, fim]: morning weights plus the scale weight of each assessment.
    A morning weight on an assessment day wins (same scale and time as the rest of the series)."""
    w = {r["data"]: r["peso_kg"] for r in conn.execute(
        "SELECT data, peso_kg FROM avaliacoes WHERE data BETWEEN ? AND ? AND peso_kg IS NOT NULL", (ini, fim))}
    w.update({r["data"]: r["kg"] for r in conn.execute("SELECT data, kg FROM pesos WHERE data BETWEEN ? AND ?", (ini, fim))})
    return w


def avg7(conn, data: str) -> float | None:
    """Mean of weigh-ins in [data-6, data]; None with fewer than 3."""
    w = list(weighins(conn, dates.shift(data, -6), data).values())
    return round(sum(w) / len(w), 2) if len(w) >= 3 else None


def weight_series(conn, ini: str, fim: str) -> list[dict]:
    w = weighins(conn, ini, fim)
    return [{"data": d, "kg": w.get(d), "media7": avg7(conn, d)} for d in dates.span(ini, fim)]


SONO_RECENTE_DIAS = 3  # a last record this old or older no longer says anything about how he is sleeping


def dias_sem_sono(conn, hoje: str) -> int | None:
    """Days since the last sleep record, or None if there has never been one."""
    last = conn.execute("SELECT max(data) FROM sono WHERE data <= ?", (hoje,)).fetchone()[0]
    return len(dates.span(last, hoje)) - 1 if last else None


def sono_recente(conn, hoje: str) -> bool:
    n = dias_sem_sono(conn, hoje)
    return n is not None and n < SONO_RECENTE_DIAS


def sleep_series(conn, ini: str, fim: str) -> list[dict]:
    rows = {r["data"]: r for r in conn.execute("SELECT * FROM sono WHERE data BETWEEN ? AND ?", (ini, fim))}
    out = []
    for d in dates.span(ini, fim):
        r = rows.get(d)
        out.append({"data": d, "horas": round(r["minutos"] / 60, 2) if r else None,
                    "nota": int(r["nota_qualidade"]) if r and r["nota_qualidade"] is not None else None})
    return out


def ref_weight(conn, data: str) -> float | None:
    """That day's weigh-in, else the 7-day average, else the latest assessment on or before it."""
    w = weighins(conn, data, data)
    if w:
        return w[data]
    a = avg7(conn, data)
    if a is not None:
        return a
    row = conn.execute("SELECT peso_kg FROM avaliacoes WHERE data<=? AND peso_kg IS NOT NULL"
                       " ORDER BY data DESC LIMIT 1", (data,)).fetchone()
    return row["peso_kg"] if row else None


def prot_per_kg(conn, data: str) -> float | None:
    w = ref_weight(conn, data)
    if not is_food_day(conn, data) or not w:
        return None
    return round(day_totals(conn, data)["prot_g"] / w, 2)
