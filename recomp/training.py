"""Training analytics: Epley e1RM, volume and per-exercise strength trend."""
from collections import defaultdict

from recomp import dates


REPS_TOL = 2           # sessions this close in reps chase the same prescription, whatever the load
SALTO_MIN_KG = 5       # one machine step is at most this, or SALTO_FRACAO of the load if larger
SALTO_FRACAO = 0.15


def e1rm(carga_kg, reps) -> float | None:
    if not carga_kg or carga_kg <= 0 or not reps:
        return None
    return round(carga_kg * (1 + reps / 30), 1)


def ate_falha(row) -> bool:
    """Premise: every set goes to failure. `falha = 0` marks one that stopped short: its reps are not
    the max at that load, so it says nothing about strength (it still counts as volume)."""
    return "falha" not in row.keys() or row["falha"] is None or bool(row["falha"])


def _reps(row) -> float:
    if row["reps_texto"]:
        return sum(float(x) for x in str(row["reps_texto"]).replace("x", "*").split("*") if x.strip())
    return row["reps"] or 0


def set_volume(row) -> float:
    return _reps(row) * (row["carga_kg"] or 0)


def _sets(conn, ini: str, fim: str):
    return conn.execute(
        "SELECT t.data, s.* FROM series s JOIN treinos t ON t.id = s.treino_id"
        " WHERE t.data BETWEEN ? AND ? ORDER BY t.data, s.id", (ini, fim)).fetchall()


def salto_plausivel(a, b, passo=None) -> bool:
    """Could a → b be one machine step? A bigger move is a load chosen on purpose, not the machine's increment."""
    return abs(a - b) <= max(SALTO_MIN_KG, SALTO_FRACAO * max(a, b), passo or 0)


def topo_sessao(sets) -> tuple:
    """A session's top load and the best reps at it (None when it only has cluster sets)."""
    simples = [s for s in sets if not s["reps_texto"] and s["reps"]]
    top = max((s["carga_kg"] or 0) for s in (simples or sets))
    return top, max((s["reps"] for s in simples if (s["carga_kg"] or 0) == top), default=None)


def prescricoes(dias: dict, passo=None) -> list[list[str]]:
    """One machine's session dates split by rep prescription, oldest-trained first: a machine can be 3×20 in one
    workout and 3×12 in another, and neither session says anything about progress in the other.
    A session continues a prescription when it chases about the same reps, or when its load is within a machine
    step of it (a failed increase is still the same prescription); otherwise it starts a new one."""
    grupos = []
    for d in sorted(dias):
        top, reps = topo_sessao(dias[d])
        candidatos = []
        for g in sorted(grupos, key=lambda g: g[-1], reverse=True):  # on a tie, the one trained last
            top_g, reps_g = topo_sessao(dias[g[-1]])
            gap = abs(reps - reps_g) if reps is not None and reps_g is not None else 0
            if gap <= REPS_TOL or salto_plausivel(top, top_g, passo):
                candidatos.append((gap, g))
        if candidatos:
            min(candidatos, key=lambda c: c[0])[1].append(d)
        else:
            grupos.append([d])
    return sorted(grupos, key=lambda g: g[-1])


def comparar_sessoes(cur: list, ant: list | None) -> dict:
    """Progress between two sessions of an exercise: the top load decides; at the same load, the reps at it."""
    def topo(sets):
        sets = [s for s in sets if ate_falha(s)] or sets  # nothing to failure: compare what was done
        top = max(s["carga_kg"] or 0 for s in sets)
        at_top = [_reps(s) for s in sets if (s["carga_kg"] or 0) == top]
        return top, round(sum(at_top) / len(at_top), 1)
    carga, reps = topo(cur)
    out = {"status": "primeira", "carga": carga, "reps": reps}
    if ant:
        carga_ant, reps_ant = topo(ant)
        dkg, dreps = round(carga - carga_ant, 2), round(reps - reps_ant, 1)
        delta = dkg or dreps
        out.update(status="progressao" if delta > 0 else "reducao" if delta < 0 else "manteve",
                   carga_ant=carga_ant, reps_ant=reps_ant, delta_kg=dkg, delta_reps=dreps)
    return out


def volume_by_day(conn, ini: str, fim: str) -> dict[str, float]:
    out = defaultdict(float)
    for s in _sets(conn, ini, fim):
        out[s["data"]] += set_volume(s)
    return dict(out)


def strength(conn, ini: str, fim: str) -> list[dict]:
    """Best set (by e1RM) per exercise per day; cluster sets (reps_texto) are excluded. e1RM from different rep
    prescriptions don't compare, so the trend (`comparaveis`, `delta_pct`) uses only the current prescription."""
    passos = {r["nome"]: r["passo_kg"] for r in conn.execute("SELECT nome, passo_kg FROM exercicios")}
    best = {}  # (exercicio, data) -> session
    dias = defaultdict(lambda: defaultdict(list))  # exercicio -> data -> sets
    for s in _sets(conn, ini, fim):
        if s["reps_texto"] or not ate_falha(s):
            continue
        v = e1rm(s["carga_kg"], s["reps"])
        if v is None:
            continue
        dias[s["exercicio"]][s["data"]].append(s)
        k = (s["exercicio"], s["data"])
        if k not in best or v > best[k]["e1rm"]:
            best[k] = {"data": s["data"], "carga": s["carga_kg"], "reps": s["reps"], "e1rm": v}
    by_ex = defaultdict(list)
    for (ex, _), sess in sorted(best.items(), key=lambda kv: kv[0][1]):
        by_ex[ex].append(sess)
    out = []
    for ex, sess in by_ex.items():
        atual = set(prescricoes(dias[ex], passos.get(ex))[-1])
        comp = [x for x in sess if x["data"] in atual]
        first, last = comp[0]["e1rm"], comp[-1]["e1rm"]
        out.append({
            "exercicio": ex, "sessoes": sess, "ultima": sess[-1], "comparaveis": comp,
            "recorde": max(sess, key=lambda x: x["e1rm"]),
            "delta_pct": round((last - first) / first * 100, 1) if len(comp) > 1 else None,
        })
    return sorted(out, key=lambda x: x["exercicio"])


def forca_subiu(comparaveis: list[dict]) -> bool:
    """Newer half of the sessions against the older half, never overlapping: with two, the last against the first."""
    e = [x["e1rm"] for x in comparaveis]
    meio = len(e) // 2
    return sum(e[-meio:]) / meio > sum(e[:meio]) / meio


SEM_GRUPO = "Sem grupo"
ROTACAO_SESSOES = 10  # the rotation is read from the last 10 workouts with sets: two rounds of the 5-workout split


def rotacao(conn, hoje: str) -> list[str]:
    """The split rotates in a fixed order: the workout names among the last ROTACAO_SESSOES workouts with sets
    (cardio has no sets), next one first (the one trained longest ago). Counting sessions, not days, keeps the
    rotation intact after a gap in logging."""
    rows = conn.execute(
        "SELECT nome, max(data) ultima FROM (SELECT t.nome, t.data FROM treinos t WHERE t.data <= ?"
        " AND EXISTS (SELECT 1 FROM series s WHERE s.treino_id = t.id) ORDER BY t.data DESC, t.id DESC LIMIT ?)"
        " GROUP BY nome ORDER BY ultima, nome", (hoje, ROTACAO_SESSOES)).fetchall()
    ordem = [r["nome"] for r in rows]
    # fichas outside that window: a workout trained long ago comes first (the longest ago), one never trained
    # comes last, in the order its ficha was created
    fora = conn.execute(
        "SELECT f.treino, (SELECT max(t.data) FROM treinos t WHERE t.nome = f.treino AND t.data <= ? AND EXISTS"
        " (SELECT 1 FROM series s WHERE s.treino_id = t.id)) ultima FROM fichas f ORDER BY f.criado_em, f.id",
        (hoje,)).fetchall()
    fora = [r for r in fora if r["treino"] not in ordem]
    antigos = [r["treino"] for r in sorted((r for r in fora if r["ultima"]), key=lambda r: r["ultima"])]
    return antigos + ordem + [r["treino"] for r in fora if not r["ultima"]]


def proximo_treino(conn, hoje: str) -> str | None:
    ordem = rotacao(conn, hoje)
    return ordem[0] if ordem else None


def ungrouped(conn, ini: str, fim: str) -> list[str]:
    """Exercises trained in [ini, fim] that have no muscle group in the catalog."""
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT s.exercicio FROM series s JOIN treinos t ON t.id = s.treino_id"
        " LEFT JOIN exercicios e ON e.nome = s.exercicio"
        " WHERE t.data BETWEEN ? AND ? AND e.nome IS NULL ORDER BY s.exercicio", (ini, fim))]


def exercise_log(conn, ini: str, fim: str) -> list[dict]:
    """Every exercise trained in [ini, fim], grouped by muscle group: all sets per session, how each session
    compares with the one before it in its prescription (even if older than ini), plus the e1RM trend."""
    from recomp.records import GRUPOS
    cat = {r["nome"]: r for r in conn.execute("SELECT nome, grupo, passo_kg FROM exercicios")}
    trend = {s["exercicio"]: s for s in strength(conn, ini, fim)}
    by_ex = defaultdict(dict)  # exercicio -> data -> session
    for s in _sets(conn, "0000-00-00", fim):
        sess = by_ex[s["exercicio"]].setdefault(s["data"], {"data": s["data"], "series": [], "volume_kg": 0.0})
        sess["series"].append({"ordem": s["ordem"], "reps": s["reps"], "reps_texto": s["reps_texto"],
                               "carga_kg": s["carga_kg"], "obs": s["obs"], "falha": s["falha"]})
        sess["volume_kg"] += set_volume(s)
    groups = defaultdict(list)
    for ex, sessions in by_ex.items():
        ordered = sorted(sessions.values(), key=lambda x: x["data"])
        dias = {x["data"]: x["series"] for x in ordered}
        for grupo in prescricoes(dias, cat[ex]["passo_kg"] if ex in cat else None):
            for prev, d in zip([None, *grupo], grupo):
                sessions[d]["evolucao"] = comparar_sessoes(dias[d], prev and dias[prev])
        in_period = [x for x in ordered if x["data"] >= ini]
        if not in_period:
            continue
        t = trend.get(ex, {})
        groups[cat[ex]["grupo"] if ex in cat else SEM_GRUPO].append({
            "exercicio": ex, "treinos": in_period,
            "sessoes": t.get("sessoes", []), "ultima": t.get("ultima"), "recorde": t.get("recorde"),
            "delta_pct": t.get("delta_pct")})
    order = [*GRUPOS, SEM_GRUPO]
    return [{"grupo": g, "exercicios": sorted(groups[g], key=lambda x: x["exercicio"])}
            for g in order if g in groups]
