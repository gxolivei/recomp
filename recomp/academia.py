"""Data for the gym app's screens: the day plan, exercise history, workout summary.

Reads only, except `pular`. Callers own the transaction (nothing is committed here).
"""
from datetime import datetime, timedelta

from recomp import dates, progressao, projecao, records
from recomp.training import volume_by_day
from recomp.progressao import FAIXA_REPS, MIN_REPS, PASSO_PADRAO
from recomp.training import SEM_GRUPO, comparar_sessoes, rotacao, set_volume


def _treino_hoje(conn, hoje, nome=None):
    sql, args = "SELECT * FROM treinos WHERE data=?", [hoje]
    if nome:
        sql, args = sql + " AND nome=?", [*args, nome]
    return conn.execute(sql + " ORDER BY id DESC", args).fetchone()


def _series_do_treino(conn, treino_id) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM series WHERE treino_id=? ORDER BY id", (treino_id,))]


def _sessao(sets) -> dict:
    """{exercise (substitutes mapped back to the original): sets}, in order of first appearance."""
    out = {}
    for s in sets:
        out.setdefault(s["substitui"] or s["exercicio"], []).append(s)
    return out


def ficha(conn, treino) -> dict | None:
    """The workout's ficha (its template), exercises in order, or None."""
    f = conn.execute("SELECT * FROM fichas WHERE treino=?", (treino,)).fetchone()
    if f is None:
        return None
    exs = [dict(r) for r in conn.execute(
        "SELECT exercicio, series, carga_kg FROM ficha_exercicios WHERE ficha_id=? ORDER BY ordem, id", (f["id"],))]
    return {"id": f["id"], "treino": f["treino"], "exercicios": exs}


def carga_da_ficha(conn, treino: str | None, exercicio: str) -> float | None:
    """The starting load a ficha gives an exercise (the workout's own ficha, else any ficha that has it). Callers
    use it only while the exercise has no history: then progression decides."""
    sql = ("SELECT fe.carga_kg FROM ficha_exercicios fe JOIN fichas f ON f.id = fe.ficha_id"
           " WHERE fe.exercicio=? AND fe.carga_kg IS NOT NULL ORDER BY (f.treino = ?) DESC, f.criado_em, f.id")
    r = conn.execute(sql, (exercicio, treino or "")).fetchone()
    return r["carga_kg"] if r else None


def ficha_para_editar(conn, hoje: str, treino: str) -> dict:
    """The form's starting point: the ficha, else the last session's exercises (no loads), else an empty list."""
    cat = _catalogo(conn)
    grupo = lambda e: (cat.get(e) or {}).get("grupo", SEM_GRUPO)
    f = ficha(conn, treino)
    if f:
        return {"treino": treino, "origem": "ficha",
                "exercicios": [{**e, "grupo": grupo(e["exercicio"])} for e in f["exercicios"]]}
    base = _base(conn, hoje, treino)
    if base:
        return {"treino": treino, "origem": "sessao",
                "exercicios": [{"exercicio": e, "grupo": grupo(e), "series": min(n, records.FICHA_SERIES[1]), "carga_kg": None}
                               for e, n in base]}
    return {"treino": treino, "origem": "nova", "exercicios": []}


def _nome_treino(nome: str) -> str:
    return " ".join(str(nome or "").split())


def salvar_ficha(conn, treino: str, exercicios: list, novo: bool = False) -> int:
    """Creates the workout's ficha or replaces its exercise list, through `records` (same validation as the CLI).
    `novo` (the "Novo treino" form): refuse a name already used by a ficha or a session, in any case or spacing,
    so a new workout never overwrites an existing one."""
    treino = _nome_treino(treino)
    if not treino:
        raise records.ValidationError("dê um nome ao treino")
    if novo:
        chave = treino.casefold()
        usados = {_nome_treino(r[0]).casefold(): r[0] for r in conn.execute(
            "SELECT treino FROM fichas UNION SELECT nome FROM treinos")}
        if chave in usados:
            raise records.ValidationError(f"já existe um treino chamado \"{usados[chave]}\": abra-o em Treinos para editar")
    f = conn.execute("SELECT id FROM fichas WHERE treino=?", (treino,)).fetchone()
    exs = [{k: e[k] for k in ("exercicio", "series", "carga_kg") if k in e and e[k] not in (None, "")}
           for e in exercicios if isinstance(e, dict)]
    if f:
        records.edit(conn, "ficha", f["id"], {"exercicios": exs})
        return f["id"]
    return records.add(conn, "ficha", {"treino": treino, "exercicios": exs})


def _sem_pulos_de_hoje(conn, hoje, treino, lista):
    hoje_t = _treino_hoje(conn, hoje, treino)
    if not hoje_t:
        return lista
    pulados = {r["exercicio"] for r in conn.execute("SELECT exercicio FROM treino_pulos WHERE treino_id=?",
                                                    (hoje_t["id"],))}
    return [(e, n) for e, n in lista if e not in pulados]


def _base(conn, hoje, treino) -> list[tuple[str, int]]:
    """[(exercise, planned sets)] of the workout, today's skips left out. With a ficha, the ficha's list; without,
    its last session before today, with the exercises skipped in that session restored from the last session
    that had them."""
    f = ficha(conn, treino)
    if f:
        return _sem_pulos_de_hoje(conn, hoje, treino, [(e["exercicio"], e["series"]) for e in f["exercicios"]])
    sessoes = conn.execute(
        "SELECT t.id FROM treinos t WHERE t.nome=? AND t.data < ? AND EXISTS (SELECT 1 FROM series s"
        " WHERE s.treino_id = t.id) ORDER BY t.data DESC, t.id DESC", (treino, hoje)).fetchall()
    if not sessoes:
        return []
    sess = [_sessao(_series_do_treino(conn, r["id"])) for r in sessoes]
    lista = [(ex, len(sets)) for ex, sets in sess[0].items()]
    for p in conn.execute("SELECT exercicio FROM treino_pulos WHERE treino_id=? ORDER BY id", (sessoes[0]["id"],)):
        ex = p["exercicio"]
        if any(e == ex for e, _ in lista):
            continue
        for antes in sess[1:]:
            if ex in antes:
                nomes = list(antes)
                depois = [e for e in nomes[nomes.index(ex) + 1:] if any(e == x for x, _ in lista)]
                pos = next((i for i, (e, _) in enumerate(lista) if e in depois), len(lista))
                lista.insert(pos, (ex, len(antes[ex])))
                break
    return _sem_pulos_de_hoje(conn, hoje, treino, lista)


def _prescricao(item, treino) -> dict:
    """The prescription of this workout for an exercise (fallback: the latest one) from `recomendar`."""
    if item is None:
        return {}
    for p in item["prescricoes"]:
        if p["treino"] == treino:
            return p
    return item


def _ex(conn, nome, ordem, previstas, treino, item, cat, feitas_rows, substitui=None, carga_ficha=None) -> dict:
    pres = _prescricao(item, treino)
    prox = pres.get("proxima") or {}
    # the ficha's starting load counts only while the exercise has no history: then progression decides
    carga = prox.get("carga") or (carga_ficha if item is None else None) or 0.0
    alvo = prox.get("reps_alvo")
    passo = item["passo_kg"] if item else (cat.get(nome) or {}).get("passo_kg") or PASSO_PADRAO
    presc = {"reps_alvo": alvo, "passo_kg": passo, "e1rm": pres.get("e1rm") or (item or {}).get("e1rm")}
    feitas = [{"id": s["id"], "ordem": s["ordem"], "carga_kg": s["carga_kg"], "reps": s["reps"],
               "falha": bool(s["falha"])} for s in feitas_rows]
    sugestao = None
    if feitas and feitas[-1]["reps"] is not None and feitas[-1]["carga_kg"] is not None:
        u = feitas[-1]
        sugestao = progressao.sugerir_serie(presc, u["carga_kg"], int(u["reps"]), u["falha"],
                                            len(feitas) >= previstas)
    # offline the app reads these instead of recomputing the rule: the outcome of a set to failure
    # at the planned load, as a middle set and as the last planned one, and of a set stopped before failure
    tabela = progressao.tabela_decisao(presc, carga, False)
    tabela_ultima = progressao.tabela_decisao(presc, carga, True)
    sem_falha = progressao.sugerir_serie(presc, carga, 1, False, len(feitas) + 1 >= previstas)
    return {"exercicio": nome, "grupo": item["grupo"] if item else (cat.get(nome) or {}).get("grupo", SEM_GRUPO),
            "ordem": ordem, "series_previstas": previstas, "carga": carga, "reps_alvo": alvo,
            "piso": max(MIN_REPS, alvo - FAIXA_REPS) if alvo else None, "passo_kg": passo,
            "calibracao": bool(prox.get("calibracao")),
            "motivo": prox.get("motivo") or ("Carga inicial da ficha: registre até a falha." if carga and item is None
                                             else "Sem histórico: escolha a carga e registre até a falha."),
            "substitui": substitui, "feitas": feitas, "sugestao": sugestao,
            "tabela": {str(r): v for r, v in tabela.items()},
            "tabela_ultima": {str(r): v for r, v in tabela_ultima.items()}, "sem_falha": sem_falha}


def _catalogo(conn) -> dict:
    return {r["nome"]: dict(r) for r in conn.execute("SELECT nome, grupo, passo_kg FROM exercicios")}


def _itens(conn, hoje, nomes, sem_sessoes_de_hoje=False) -> dict:
    return {i["exercicio"]: i for i in progressao.recomendar(conn, hoje, list(nomes),
                                                              sem_sessoes_de_hoje)["exercicios"]}


def plano_hoje(conn, hoje: str, treino: str | None = None) -> dict:
    treinos = rotacao(conn, hoje)
    t_hoje = _treino_hoje(conn, hoje, treino)
    if treino is None:
        sets_hoje = t_hoje and conn.execute("SELECT 1 FROM series WHERE treino_id=?", (t_hoje["id"],)).fetchone()
        treino = t_hoje["nome"] if sets_hoje else (treinos[0] if treinos else None)
        t_hoje = _treino_hoje(conn, hoje, treino) if treino else None
    if treino is None:
        return {"data": hoje, "treino": None, "treinos": treinos, "treino_id": None, "ultima": None,
                "tem_ficha": False, "exercicios": []}
    base = _base(conn, hoje, treino)
    feitas_hoje = {}  # exercise done today -> sets, in order of appearance
    for s in (_series_do_treino(conn, t_hoje["id"]) if t_hoje else []):
        feitas_hoje.setdefault(s["exercicio"], []).append(s)
    subs = {}  # original -> substitute done today
    for ex, sets in feitas_hoje.items():
        orig = next((s["substitui"] for s in sets if s["substitui"]), None)
        if orig:
            subs[orig] = ex
    # the recommendation of each exercise leaves today's sets out, so the plan does not move while logging
    cat = _catalogo(conn)
    itens = _itens(conn, hoje, [*(e for e, _ in base), *feitas_hoje], sem_sessoes_de_hoje=True)
    f = ficha(conn, treino)
    plan, usados = [], set()
    for ordem, (ex, n) in enumerate(base, 1):
        nome = subs.get(ex, ex)
        usados.add(nome)
        plan.append(_ex(conn, nome, ordem, n, treino, itens.get(nome), cat, feitas_hoje.get(nome, []),
                        ex if nome != ex else None, carga_da_ficha(conn, treino, nome)))
    for ex, sets in feitas_hoje.items():  # done today but not in the plan: an exercise added on the spot
        if ex not in usados:
            plan.append(_ex(conn, ex, len(plan) + 1, len(sets), treino, itens.get(ex), cat, sets,
                            next((s["substitui"] for s in sets if s["substitui"]), None)))
    # `data`: the day this plan is for; a saved copy from another day must never pass for today's
    # `ultima`: the workout's last session before today, for the Treinos page
    ultima = conn.execute("SELECT max(t.data) FROM treinos t WHERE t.nome=? AND t.data < ? AND EXISTS"
                          " (SELECT 1 FROM series s WHERE s.treino_id = t.id)", (treino, hoje)).fetchone()[0]
    return {"data": hoje, "treino": treino, "treinos": treinos, "treino_id": t_hoje["id"] if t_hoje else None,
            "ultima": ultima, "tem_ficha": f is not None, "exercicios": plan}


def trocar(conn, hoje: str, treino: str, original: str, substituta: str) -> dict:
    """The substitute as it would appear in the plan. Records nothing until a set is logged."""
    base = _base(conn, hoje, treino)
    pos, previstas = next(((i, n) for i, (e, n) in enumerate(base, 1) if e == original), (len(base) + 1, 3))
    itens = _itens(conn, hoje, [substituta])
    return _ex(conn, substituta, pos, previstas, treino, itens.get(substituta), _catalogo(conn), [], original,
               carga_da_ficha(conn, treino, substituta))


def alternativas(conn, hoje: str, exercicio: str, treino: str | None = None) -> list[dict]:
    """Same-group machines, each with the load of `treino`'s prescription (the latest one without it)."""
    cat = _catalogo(conn)
    grupo = (cat.get(exercicio) or {}).get("grupo")
    if grupo is None:
        return []
    nomes = sorted(n for n, c in cat.items() if c["grupo"] == grupo and n != exercicio)
    itens = _itens(conn, hoje, nomes)
    out = []
    for n in nomes:
        i = itens.get(n)
        prox = _prescricao(i, treino).get("proxima") or {}
        out.append({"exercicio": n, "grupo": grupo, "ultima": i["ultima"] if i else None,
                    "carga": prox.get("carga") or (carga_da_ficha(conn, treino, n) if i is None else None),
                    "reps_alvo": prox.get("reps_alvo"),
                    "calibracao": bool(prox.get("calibracao")),
                    "passo_kg": i["passo_kg"] if i else cat[n]["passo_kg"] or PASSO_PADRAO})
    return out


def pular(conn, hoje: str, treino: str, exercicio: str) -> int:
    t = _treino_hoje(conn, hoje, treino)
    tid = t["id"] if t else records.add(conn, "treino", {"data": hoje, "nome": treino, "fonte": "informado",
                                                         "confianca": "alta"})
    dup = conn.execute("SELECT id FROM treino_pulos WHERE treino_id=? AND exercicio=?", (tid, exercicio)).fetchone()
    return dup["id"] if dup else records.add(conn, "pulo", {"treino_id": tid, "exercicio": exercicio})


def historico(conn, exercicio: str, hoje: str, treino: str | None = None) -> dict:
    """Sessions, notes and technique of a machine; the next load and strength are those of `treino`'s
    prescription (the latest one without it), like the plan."""
    rows = conn.execute(
        "SELECT t.id treino_id, t.data, t.nome treino, t.anexo_id, s.id, s.ordem, s.carga_kg, s.reps, s.reps_texto,"
        " s.falha, s.obs, s.substitui FROM series s JOIN treinos t ON t.id = s.treino_id"
        " WHERE s.exercicio=? AND t.data <= ? ORDER BY t.data DESC, t.id DESC, s.id", (exercicio, hoje)).fetchall()
    sessoes = {}
    for r in rows:
        s = sessoes.setdefault(r["treino_id"], {"data": r["data"], "treino": r["treino"], "series": [],
                                                "anexo_id": r["anexo_id"]})
        s["series"].append({"id": r["id"], "ordem": r["ordem"], "carga_kg": r["carga_kg"], "reps": r["reps"],
                            "reps_texto": r["reps_texto"], "falha": bool(r["falha"]), "obs": r["obs"],
                            "substitui": r["substitui"]})
    item = _itens(conn, hoje, [exercicio]).get(exercicio) or {}
    pres = _prescricao(item or None, treino)
    proxima = pres.get("proxima")
    if not item and (cf := carga_da_ficha(conn, treino, exercicio)):  # no history yet: the ficha's starting load
        proxima = {"acao": "manter", "carga": cf, "reps_alvo": None, "calibracao": False, "cenarios": [],
                   "motivo": "Carga inicial da ficha: registre até a falha."}
    tecnica = next((t for t in records.list_records(conn, "tecnica") if t["exercicio"] == exercicio), None)
    notas = [n for n in records.list_records(conn, "nota") if n["exercicio"] == exercicio][::-1]
    return {"exercicio": exercicio, "sessoes": list(sessoes.values()), "proxima": proxima,
            "e1rm": pres.get("e1rm"), "e1rm_sd": pres.get("e1rm_sd"),
            "tendencia_pct_sem": pres.get("tendencia_pct_sem"), "recorde_carga": item.get("recorde_carga"),
            "passo_kg": item.get("passo_kg"), "tecnica": tecnica, "notas": notas}


def maquinas(conn) -> list[dict]:
    por_grupo = {}
    for r in conn.execute("SELECT nome, grupo FROM exercicios ORDER BY nome"):
        por_grupo.setdefault(r["grupo"], []).append(r["nome"])
    return [{"grupo": g, "exercicios": por_grupo[g]} for g in records.GRUPOS if g in por_grupo]


def _fim(inicio, duracao):
    if not inicio or duracao is None:
        return None
    try:
        if len(inicio) == 5:
            return (datetime.strptime(inicio, "%H:%M") + timedelta(minutes=duracao)).strftime("%H:%M")
        return (datetime.fromisoformat(inicio) + timedelta(minutes=duracao)).isoformat(timespec="seconds")
    except ValueError:
        return None


def recordes_sessao(anteriores: list[dict], sessao: list[dict], exercicio: str) -> list[dict]:
    """A session's records against every earlier set of the exercise: a load above all earlier loads, else more
    reps than ever at a load used before (sets logged as text, with no rep count, set no rep record)."""
    if not anteriores or not sessao:
        return []
    topo, topo_ant = max(s["carga_kg"] or 0 for s in sessao), max(s["carga_kg"] or 0 for s in anteriores)
    if topo > topo_ant:
        return [{"exercicio": exercicio, "tipo": "carga", "carga_kg": topo, "anterior_kg": topo_ant}]
    melhor = None
    for s in sessao:
        carga, reps = s["carga_kg"] or 0, s.get("reps")
        ant = [a["reps"] for a in anteriores if (a["carga_kg"] or 0) == carga and a.get("reps") is not None]
        if reps is None or not ant or reps <= max(ant):
            continue
        if melhor is None or (carga, reps) > (melhor["carga_kg"], melhor["reps"]):
            melhor = {"exercicio": exercicio, "tipo": "reps", "carga_kg": carga, "reps": reps, "anterior_reps": max(ant)}
    return [melhor] if melhor else []


def fim_treino(conn, treino_id: int, hoje: str) -> dict:
    t = conn.execute("SELECT * FROM treinos WHERE id=?", (treino_id,)).fetchone()
    if t is None:
        raise records.ValidationError(f"treino {treino_id} não existe")
    sets = _series_do_treino(conn, treino_id)
    nomes = list(dict.fromkeys(s["exercicio"] for s in sets))
    itens = _itens(conn, hoje, nomes)
    cat = _catalogo(conn)
    proximas = []
    for n in nomes:
        prox = _prescricao(itens.get(n), t["nome"]).get("proxima") if n in itens else None
        if prox:
            proximas.append({"exercicio": n, "carga": prox["carga"], "acao": prox["acao"]})
    recordes, progrediu = [], 0
    for n in nomes:
        agora = [x for x in sets if x["exercicio"] == n]
        antes = [dict(r) for r in conn.execute(
            "SELECT s.*, x.data FROM series s JOIN treinos x ON x.id = s.treino_id WHERE s.exercicio=?"
            " AND s.treino_id != ? AND (x.data < ? OR (x.data = ? AND x.id < ?)) ORDER BY x.data, x.id, s.id",
            (n, treino_id, t["data"], t["data"], treino_id))]
        recordes += recordes_sessao(antes, agora, n)
        ultima = [x for x in antes if antes and x["treino_id"] == antes[-1]["treino_id"]]
        if ultima and comparar_sessoes(agora, ultima)["status"] == "progressao":
            progrediu += 1
    grupos = {(cat.get(n) or {}).get("grupo", SEM_GRUPO) for n in nomes}
    return {"series": len(sets), "inicio": t["inicio"], "fim": _fim(t["inicio"], t["duracao_min"]),
            "volume_kg": float(sum(set_volume(s) for s in sets)), "proximas": proximas, "recordes": recordes,
            "progresso": {"n": progrediu, "de": len(nomes)},
            "volume_semana": [v for v in progressao.volume_semanal(conn, hoje) if v["grupo"] in grupos]}


def treinos(conn, hoje: str) -> list[dict]:
    """The Treinos page, fresh from the DB: every workout in rotation order (next first), with its last session
    before today, whether it was done today, and the exercises and sets its plan has."""
    out = []
    for nome in rotacao(conn, hoje):
        base = _base(conn, hoje, nome)
        ultima = conn.execute("SELECT max(t.data) FROM treinos t WHERE t.nome=? AND t.data < ? AND EXISTS"
                              " (SELECT 1 FROM series s WHERE s.treino_id = t.id)", (nome, hoje)).fetchone()[0]
        feito = conn.execute("SELECT 1 FROM treinos t WHERE t.nome=? AND t.data = ? AND EXISTS"
                             " (SELECT 1 FROM series s WHERE s.treino_id = t.id)", (nome, hoje)).fetchone() is not None
        out.append({"nome": nome, "ultima": ultima, "feito_hoje": feito, "tem_ficha": ficha(conn, nome) is not None,
                    "exercicios": [e for e, _ in base], "series": sum(n for _, n in base)})
    return out


def _semana_treino(conn, ini, hoje):
    """Workouts and volume of the week starting `ini` (Monday), up to today: training only, whatever else was logged."""
    ate = min(dates.shift(ini, 6), hoje)
    n = conn.execute("SELECT count(*) FROM treinos WHERE data BETWEEN ? AND ? AND EXISTS"
                     " (SELECT 1 FROM series s WHERE s.treino_id = treinos.id)", (ini, ate)).fetchone()[0]
    return {"ini": ini, "treinos": n, "volume_t": round(sum(volume_by_day(conn, ini, ate).values()) / 1000, 1)}


def progresso(conn, hoje: str) -> dict:
    """The Progresso tab: only what was won. Body from the assessments (measured), the projection as an estimate
    with its range, the records of the last 30 days, this week against the last, and the exercises clearly rising."""
    avs = [dict(r) for r in conn.execute(
        "SELECT data, peso_kg, gord_pct, gord_kg, muscular_kg FROM avaliacoes WHERE data <= ? ORDER BY data", (hoje,))]
    for a in avs:
        if a["gord_kg"] is None and a["peso_kg"] and a["gord_pct"] is not None:
            a["gord_kg"] = round(a["peso_kg"] * a["gord_pct"] / 100, 2)
    corpo = None
    if len(avs) >= 2:
        corpo = {k: {c: a[c] for c in ("data", "gord_kg", "muscular_kg", "gord_pct")} for k, a in (("de", avs[0]), ("ate", avs[-1]))}
    est = projecao.estimar(conn, hoje)
    estimativa = None
    if est and est.get("estado"):
        e = est["estado"]
        estimativa = {"data": e["data"], "bf_pct": e["bf_pct"], "bf_sd": e["bf_sd"],
                      "preliminar": not (est.get("dados") or {}).get("pronto")}
    desde, por_ex = dates.shift(hoje, -30), {}
    for r in conn.execute("SELECT s.exercicio, s.carga_kg, s.reps, s.treino_id, x.data FROM series s"
                          " JOIN treinos x ON x.id = s.treino_id WHERE x.data <= ? ORDER BY x.data, x.id, s.id", (hoje,)):
        por_ex.setdefault(r["exercicio"], {}).setdefault(r["treino_id"], []).append(dict(r))
    recordes = []
    for ex, sessoes in por_ex.items():
        antes = []
        for sets in sessoes.values():
            if sets[0]["data"] >= desde:
                recordes += [{**x, "data": sets[0]["data"]} for x in recordes_sessao(antes, sets, ex)]
            antes += sets
    recordes.sort(key=lambda x: x["data"], reverse=True)
    # current trends only (an exercise 3+ weeks without a record is recalibrating), rising past the 95% band
    tendencias = [e for e in progressao.recomendar(conn, hoje)["exercicios"]
                  if e.get("tendencia_pct_sem") is not None and not (e.get("proxima") or {}).get("calibracao")]
    # the previous week only when something was logged in it: an unlogged week is not a measured zero
    semana = [_semana_treino(conn, dates.shift(dates.monday(hoje), -7 * i), hoje) for i in (0, 1)]
    semana = [w for i, w in enumerate(semana) if i == 0 or w["treinos"]]
    return {"corpo": corpo, "avaliacoes": [{"data": a["data"], "gord_pct": a["gord_pct"]} for a in avs if a["gord_pct"] is not None],
            "estimativa": estimativa, "recordes": recordes,
            "semana": semana,
            "forca": {"subindo": sum(1 for e in tendencias if e["tendencia_pct_sem"] - 1.96 * (e.get("tendencia_sd") or 0) > 0),
                      "total": len(tendencias)}}
