"""When each scheduled medication is due."""
from recomp import dates


def proximas(conn, data: str) -> list[dict]:
    """Each scheduled medication with its last application and the next one due."""
    out = []
    for p in conn.execute("SELECT * FROM protocolo WHERE intervalo_dias IS NOT NULL AND (fim IS NULL OR fim>=?)"
                          " ORDER BY id", (data,)):
        last = conn.execute("SELECT max(data) FROM doses WHERE protocolo_id=?", (p["id"],)).fetchone()[0]
        nxt = dates.shift(last, int(p["intervalo_dias"])) if last else p["inicio"]  # no dose yet: first application
        if p["fim"] and nxt and nxt > p["fim"]:  # superseded by a newer schedule
            continue
        out.append({"nome": p["nome"], "ultima": last, "proxima": nxt})
    return out
