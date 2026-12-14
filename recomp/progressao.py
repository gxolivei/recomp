"""Load progression for hypertrophy: per-exercise strength filter + double progression.

Premise: every set goes to failure, so logged reps are the max reps at that load. A set logged with
`falha = 0` stopped short: it is left out of the strength estimate and of the reps target.
"""
import math
from collections import defaultdict
from datetime import date

from recomp import dates
from recomp.training import SEM_GRUPO, ate_falha, comparar_sessoes, e1rm, prescricoes, salto_plausivel

FAIXA_REPS = 4                 # hypertrophy range: [alvo − 4, alvo], never below MIN_REPS
MIN_REPS = 6
PASSO_PADRAO = 2.5             # kg, when the machine's step is unknown
SD_OBS = 0.05                  # e1RM from a failure set: ±5%
SD_SLOPE0, SD_SLOPE_WALK = 0.004, 0.0005   # fraction of e1RM per day
VOLUME_REF = (10, 20)          # hard sets per muscle group per week (general hypertrophy reference)
VOLUME_JANELA = 14             # days averaged into sets/week (see volume_semanal)
SONO_FOLGA_H = 1.0             # this much under the sleep target holds a load increase
GAP_CALIBRACAO = 21            # days without a record: the next session recalibrates its load (the trend crosses the gap)
SALTO_SIGMAS = 3               # a session this far from the prediction is a new level, not noise


def _sessions(conn, ate, incluir_ate=True):
    """Sets up to `ate` (or before it, without `incluir_ate`), by exercise and day."""
    rows = conn.execute(
        "SELECT t.data, t.nome treino, s.exercicio, s.reps, s.reps_texto, s.carga_kg, s.falha FROM series s"
        " JOIN treinos t ON t.id = s.treino_id"
        f" WHERE t.data {'<=' if incluir_ate else '<'} ? ORDER BY t.data, s.id", (ate,)).fetchall()
    out = defaultdict(lambda: defaultdict(list))  # exercicio -> data -> sets
    for r in rows:
        out[r["exercicio"]][r["data"]].append(dict(r))
    return out


def _step(by_day, grupos, catalog_step) -> tuple[float, str]:
    """The machine's load increment: from the catalog, else the smallest jump between top loads of sessions of the
    same prescription, else a default. Jumps inside one session are warm-up ramps, jumps between prescriptions are
    other reps, and a jump too big to be one step is a load chosen on purpose: none is the machine's increment."""
    if catalog_step:
        return catalog_step, "catalogo"
    diffs = []
    for g in grupos:
        tops = sorted({max(s["carga_kg"] or 0 for s in by_day[d]) for d in g} - {0})
        diffs += [round(b - a, 2) for a, b in zip(tops, tops[1:]) if b - a >= 0.5 and salto_plausivel(a, b)]
    return (min(diffs), "historico") if diffs else (PASSO_PADRAO, "padrao")


def _filter(points):
    """2-state Kalman (e1RM, slope/day) over [(day_index, e1rm)]; returns (e1rm, sd, slope, slope_sd)."""
    d0, z0 = points[0]
    x = [z0, 0.0]
    P = [[(SD_OBS * z0) ** 2, 0.0], [0.0, (SD_SLOPE0 * z0) ** 2]]
    last = d0
    for d, z in points[1:]:
        dt = d - last
        x = [x[0] + dt * x[1], x[1]]
        # a long gap is unlogged training, not a layoff: it only widens the uncertainty (q grows with dt),
        # and a real drop still trips the SALTO_SIGMAS restart below
        q = (SD_SLOPE_WALK * z) ** 2 * dt
        P = [[P[0][0] + 2 * dt * P[0][1] + dt * dt * P[1][1], P[0][1] + dt * P[1][1]],
             [P[0][1] + dt * P[1][1], P[1][1] + q]]
        s = P[0][0] + (SD_OBS * z) ** 2
        r = z - x[0]
        if abs(r) > SALTO_SIGMAS * math.sqrt(s):  # e.g. the earlier sessions were not to failure: restart at this level
            x = [z, 0.0]
            P = [[(SD_OBS * z) ** 2, 0.0], [0.0, (SD_SLOPE0 * z) ** 2]]
            last = d
            continue
        k = [P[0][0] / s, P[1][0] / s]
        x = [x[0] + k[0] * r, x[1] + k[1] * r]
        P = [[(1 - k[0]) * P[0][0], (1 - k[0]) * P[0][1]], [P[1][0] - k[1] * P[0][0], P[1][1] - k[1] * P[0][1]]]
        last = d
    return x[0], math.sqrt(P[0][0]), x[1], math.sqrt(P[1][1]), last


def _reps_at(e1, load):
    """Epley inverted: reps to failure at this load."""
    return 30 * (e1 / load - 1) if load else None


def _recommend(sets, e1_pred, step, sono_ruim, alvo_ant=None, top_ant=None):
    """alvo_ant: the reps target the session was chasing. The session's best set replaces it when it reaches it,
    or when the load jumped more than one machine step (a new prescription, not progression)."""
    work = [s for s in sets if not s["reps_texto"] and s["carga_kg"] and s["reps"]]
    curtas = [s for s in work if not ate_falha(s)]
    work = [s for s in work if ate_falha(s)]
    if curtas and not work:
        top = max(s["carga_kg"] for s in curtas)
        return {"acao": "manter", "carga": top, "reps_alvo": None,
                "motivo": f"Nenhuma série foi até a falha: mantenha {f'{top:g}'.replace('.', ',')} kg e vá até a falha"
                          " para calibrar a próxima carga."}
    if not work:
        reps = [s["reps"] for s in sets if not s["reps_texto"] and s["reps"]]
        if reps:
            alvo = int(max(reps)) + 2
            return {"acao": "manter", "carga": sets[-1]["carga_kg"], "reps_alvo": alvo,
                    "motivo": f"Sem carga registrada: a progressão é em reps, busque {alvo} em todas as séries."}
        return {"acao": "manter", "carga": sets[-1]["carga_kg"], "reps_alvo": None,
                "motivo": "Séries em cluster: sem estimativa de força; mantenha a carga e registre as reps."}
    top = max(s["carga_kg"] for s in work)
    at_top = [s["reps"] for s in work if s["carga_kg"] == top]
    alvo = int(max(at_top))  # with sets to failure, the best set is the target until a heavier load has to reach it
    if alvo_ant and alvo < alvo_ant and (top_ant is None or top - top_ant <= step):
        alvo = int(alvo_ant)
    piso = max(MIN_REPS, alvo - FAIXA_REPS)
    kg = lambda v: f"{v:g}".replace(".", ",")
    if min(at_top[:-1] or at_top) < piso:  # a drop only in the last set is fatigue from the sets before it: hold
        nova = round(top - step, 2)
        return {"acao": "reduzir", "carga": nova, "reps_alvo": alvo,
                "motivo": f"Ficou abaixo de {piso} reps em {kg(top)} kg: desça para {kg(nova)} kg e volte à faixa {piso}–{alvo}."}
    if min(at_top) < alvo:
        return {"acao": "manter", "carga": top, "reps_alvo": alvo,
                "motivo": f"Ainda não fechou {alvo} reps em todas as séries com {kg(top)} kg: mantenha e busque {alvo}."}
    nova = round(top + step, 2)
    prev = _reps_at(e1_pred, nova)
    prev = round(prev) if prev is not None else None
    if prev is not None and prev < piso:
        return {"acao": "manter", "carga": top, "reps_alvo": alvo + 2,
                "motivo": f"Fechou {alvo} reps, mas o próximo degrau ({kg(nova)} kg) daria ~{prev} reps, abaixo de {piso}:"
                          f" mantenha {kg(top)} kg e busque {alvo + 2} reps antes de subir."}
    if sono_ruim:
        return {"acao": "manter", "carga": top, "reps_alvo": alvo,
                "motivo": f"Pronto para {kg(nova)} kg, mas o sono da noite ficou abaixo da meta: segure a subida hoje."}
    return {"acao": "subir", "carga": nova, "reps_alvo": alvo,
            "motivo": f"Fechou {alvo} reps em todas as séries com {kg(top)} kg: suba para {kg(nova)} kg"
                      + (f" (previsão ~{prev} reps)." if prev is not None else ".")}


def sugerir_serie(prescricao: dict, carga: float, reps: int, falha: bool, ultima: bool) -> dict:
    """What to do on the next set, from the set just done. The only place this rule lives: the app gets
    `tabela_decisao` precomputed. prescricao = {reps_alvo, passo_kg, e1rm}."""
    alvo, passo = prescricao.get("reps_alvo"), prescricao["passo_kg"]
    kg = lambda v: f"{v:g}".replace(".", ",")

    def out(acao, c, ra, texto):
        return {"acao": acao, "carga": c, "reps_alvo": ra, "texto": texto}

    if not falha:
        return out("manter", carga, alvo, f"Mantenha {kg(carga)} kg e vá até a falha na próxima.")
    if alvo is None:
        return out("manter", carga, None, f"Mantenha {kg(carga)} kg e registre até a falha.")
    piso = max(MIN_REPS, alvo - FAIXA_REPS)
    if reps > alvo:
        nova = round(carga + passo, 2)
        # the set just done is the freshest evidence of strength: it can only raise the stored estimate
        forca = max(prescricao.get("e1rm") or 0, e1rm(carga, reps) or 0)
        prev = _reps_at(forca, nova)
        prev = round(prev) if prev is not None else None  # rounded like _recommend, before comparing
        if prev is not None and prev < piso:
            return out("manter", carga, reps + 2,
                       f"Mantenha {kg(carga)} kg e busque {reps + 2} reps: o próximo degrau ({kg(nova)} kg) daria ~{prev}.")
        return out("subir", nova, alvo, f"Suba para {kg(nova)} kg.")
    if reps >= piso:
        return out("manter", carga, alvo, f"Mantenha {kg(carga)} kg. {reps} reps, dentro da faixa ({piso}–{alvo}).")
    if ultima:
        return out("manter", carga, alvo, f"Mantenha {kg(carga)} kg: queda só na última série é fadiga.")
    nova = max(round(carga - passo, 2), 0)
    return out("reduzir", nova, alvo, f"Desça para {kg(nova)} kg. {reps} reps ficou abaixo de {piso}.")


def tabela_decisao(prescricao: dict, carga: float, ultima: bool) -> dict[int, dict]:
    """Offline table for the app: the suggestion for every reps result (to failure) from 1 to 30."""
    return {r: sugerir_serie(prescricao, carga, r, True, ultima) for r in range(1, 31)}


def _previsao(rec, e1_pred, sd):
    """Reps to failure at the recommended load, with the strength estimate's 95% range."""
    load = rec["carga"]
    if not load or e1_pred is None:
        return {}
    at = lambda e1: max(0, round(_reps_at(e1, load)))
    return {"previsao_reps": at(e1_pred), "previsao_min": at(e1_pred - 1.96 * sd), "previsao_max": at(e1_pred + 1.96 * sd)}


def _cenarios(rec, pts, dia, n_series, step):
    """What the next session's outcome would lead to, by running the same rule on it."""
    load, alvo = rec["carga"], rec["reps_alvo"]
    if not load or not alvo or not pts:
        return []
    piso = max(MIN_REPS, alvo - FAIXA_REPS)
    casos = [(f"{alvo} reps em todas as séries", alvo)]
    if piso < alvo:
        casos.append((f"{piso}–{alvo - 1} reps", alvo - 1))
    if piso > 1:
        casos.append((f"menos de {piso} reps", piso - 1))
    out = []
    for se, reps in casos:
        e1, _, slope, _, last = _filter([*pts, (dia, e1rm(load, reps))])
        sets = [{"carga_kg": load, "reps": reps, "reps_texto": None}] * n_series
        r = _recommend(sets, e1 + slope * (dia + 1 - last), step, False, alvo, load)
        out.append({"se": se, "acao": r["acao"], "carga": r["carga"], "reps_alvo": r["reps_alvo"]})
    return out


def _sono(conn, hoje):
    from recomp.targets import target_for
    r = conn.execute("SELECT minutos FROM sono WHERE data=?", (hoje,)).fetchone()
    meta = target_for(conn, hoje)
    h = r["minutos"] / 60 if r else None
    alvo = meta["sono_h"] if meta and meta["sono_h"] else None
    return {"horas": round(h, 2) if h is not None else None, "meta": alvo,
            "ruim": h is not None and alvo is not None and h < alvo - SONO_FOLGA_H}


def volume_semanal(conn, hoje) -> list[dict]:
    """Hard sets (every set goes to failure) per muscle group per week, averaged over the last VOLUME_JANELA days.

    A split that rotates every ~5 sessions puts some workouts twice in any 7 days, so one week over- or
    under-counts a group depending on the day. While the history is shorter, only the days logged count
    (never fewer than 7, so the first sessions are not inflated)."""
    primeiro = conn.execute("SELECT min(t.data) FROM series s JOIN treinos t ON t.id = s.treino_id"
                            " WHERE t.data <= ?", (hoje,)).fetchone()[0]
    if primeiro is None:
        return []
    dias = min(VOLUME_JANELA, max(7, (date.fromisoformat(hoje) - date.fromisoformat(primeiro)).days + 1))
    rows = conn.execute(
        "SELECT coalesce(e.grupo, ?) grupo, count(*) n FROM series s JOIN treinos t ON t.id = s.treino_id"
        " LEFT JOIN exercicios e ON e.nome = s.exercicio WHERE t.data BETWEEN ? AND ? GROUP BY 1",
        (SEM_GRUPO, dates.shift(hoje, -(dias - 1)), hoje)).fetchall()
    lo, hi = VOLUME_REF
    out = []
    for r in rows:
        n = r["n"] * 7 / dias
        out.append({"grupo": r["grupo"], "series": round(n, 1), "faixa": list(VOLUME_REF), "janela_dias": dias,
                    "status": "baixo" if n < lo else "alto" if n > hi else "ok"})
    return out


def _prescricao(datas, by_day, hoje, step, sono) -> dict:
    """One prescription replayed session by session: the reps target a session chases comes from the
    recommendation before it. Strength, evolution and the next load use only this prescription's sessions."""
    idx = lambda d: date.fromisoformat(d).toordinal()
    pts, alvo, top_ant = [], None, None
    for d in datas:
        ultimo = d == datas[-1]
        vals = [e1rm(s["carga_kg"], s["reps"]) for s in by_day[d] if not s["reps_texto"] and ate_falha(s)]
        vals = [v for v in vals if v]
        if vals:
            pts.append((idx(d), max(vals)))
        e1_pred = None
        if pts:
            e1, sd, slope, slope_sd, last = _filter(pts)
            e1_pred = e1 + slope * ((idx(hoje) if ultimo else idx(d)) + 1 - last)  # next session ≈ tomorrow at the earliest
        rec_d = _recommend(by_day[d], e1_pred, step, sono["ruim"] and ultimo, alvo, top_ant)
        alvo = rec_d["reps_alvo"]
        top_ant = max((s["carga_kg"] or 0) for s in by_day[d])
    ant = by_day[datas[-2]] if len(datas) > 1 else None
    evolucao = comparar_sessoes(by_day[datas[-1]], ant)
    if ant:
        evolucao["data_ant"] = datas[-2]
    item = {"treino": by_day[datas[-1]][0]["treino"], "data": datas[-1], "sessoes": len(datas), "evolucao": evolucao}
    if pts:
        n_seg = len(pts)  # the trend needs two points
        item.update(e1rm=round(e1, 1), e1rm_sd=round(sd, 1),
                    tendencia_pct_sem=round(100 * 7 * slope / e1, 2) if n_seg > 1 else None,
                    tendencia_sd=round(100 * 7 * slope_sd / e1, 2) if n_seg > 1 else None)
    if idx(hoje) - idx(datas[-1]) > GAP_CALIBRACAO and top_ant:
        kg = f"{top_ant:g}".replace(".", ",")
        rec_d.update(acao="manter", carga=top_ant, calibracao=True, cenarios=[],
                     motivo=f"Mais de 3 semanas sem registro: repita {kg} kg até a falha para recalibrar.")
        item["proxima"] = rec_d
        return item
    rec_d["calibracao"] = False
    rec_d.update(_previsao(rec_d, e1_pred, sd) if pts else {})
    n_series = max(1, sum(1 for s in by_day[datas[-1]] if (s["carga_kg"] or 0) == top_ant))
    rec_d["cenarios"] = _cenarios(rec_d, pts, idx(hoje) + 1, n_series, step)
    item["proxima"] = rec_d
    return item


def recomendar(conn, hoje: str, exercicios: list[str] | None = None, sem_sessoes_de_hoje: bool = False) -> dict:
    """Per exercise: `prescricoes` has the next load of each rep prescription, oldest-trained first (its `treino` says
    which workout uses it); the top-level evolution, strength and `proxima` are those of the one trained last.

    `sem_sessoes_de_hoje`: the sets dated `hoje` are left out, while sleep, the calibration gap and the prediction
    day still read `hoje` — the gym plan stays put while sets are being logged, and agrees with the summary."""
    cat = {r["nome"]: r for r in conn.execute("SELECT nome, grupo, passo_kg FROM exercicios")}
    sono = _sono(conn, hoje)
    out = []
    for ex, by_day in sorted(_sessions(conn, hoje, not sem_sessoes_de_hoje).items()):
        if exercicios is not None and ex not in exercicios:
            continue
        days = sorted(by_day)
        passo_cat = cat[ex]["passo_kg"] if ex in cat else None
        grupos = prescricoes(by_day, passo_cat)
        step, fonte = _step(by_day, grupos, passo_cat)
        pres = [_prescricao(g, by_day, hoje, step, sono) for g in grupos]
        tops = [(max((s["carga_kg"] or 0) for s in by_day[d]), d) for d in days]
        top_max = max(t for t, _ in tops)
        atual = {k: v for k, v in pres[-1].items() if k not in ("treino", "data", "sessoes")}
        out.append({"exercicio": ex, "grupo": cat[ex]["grupo"] if ex in cat else SEM_GRUPO, "sessoes": len(days),
                    "ultima": {"data": days[-1], "series": [{"carga_kg": s["carga_kg"], "reps": s["reps"],
                                                             "reps_texto": s["reps_texto"]} for s in by_day[days[-1]]]},
                    "recorde_carga": {"carga": top_max, "data": next(d for t, d in tops if t == top_max)} if top_max else None,
                    "passo_kg": step, "passo_fonte": fonte, **atual, "prescricoes": pres})
    return {"exercicios": out, "volume": volume_semanal(conn, hoje), "sono": sono}
