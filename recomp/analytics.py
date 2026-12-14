"""Cross-referenced reading: weekly table and the top verdict."""
from recomp import dates
from recomp.body import prot_per_kg, sono_recente, weighins
from recomp.food import day_totals, is_food_day
from recomp.targets import target_for
from recomp.training import forca_subiu, strength, volume_by_day


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 2) if xs else None


def _weights(conn, ini, fim):
    return list(weighins(conn, ini, fim).values())


def _food_days(conn, days):
    return [d for d in days if is_food_day(conn, d)]


def _strength_moves(conn, ini, fim):
    """(up, n): exercises trained in [ini, fim] whose mean e1RM beat the 14 days before, in the same rep prescription."""
    up = n = 0
    for s in strength(conn, dates.shift(ini, -14), fim):
        now = [x["e1rm"] for x in s["comparaveis"] if x["data"] >= ini]
        before = [x["e1rm"] for x in s["comparaveis"] if x["data"] < ini]
        if now and before:
            n += 1
            up += _mean(now) > _mean(before)
    return up, n


def _reading(w) -> dict:
    if w["dias_com_comida"] < 4:
        return {"nivel": "sem_dados", "texto": "Poucos dias ainda" if w["em_andamento"] else "Dados insuficientes"}
    p, s = w["prot_gkg"], w["sono_h"]
    if p is not None and p < 1.8 and w["forca_n"] and w["forca_up"] < w["forca_n"] / 2:
        return {"nivel": "critico", "texto": "Proteína baixa e força caindo"}
    if s is not None and s < 6.5:
        return {"nivel": "atencao", "texto": "Sono curto"}
    if p is not None and p < 1.8:
        return {"nivel": "atencao", "texto": "Subir proteína"}
    if w["delta"] is not None and w["delta"] > 0.3:
        return {"nivel": "atencao", "texto": "Peso subindo"}
    return {"nivel": "bom", "texto": "No caminho"}


def _week(conn, ini, fim, hoje) -> dict:
    """A Monday-Sunday week as of hoje. An open week covers what already happened, and today's meals wait for the day to close."""
    aberta, ate = fim >= hoje, min(fim, hoje)
    food = _food_days(conn, dates.span(ini, min(fim, dates.shift(hoje, -1))))
    pesagens = _weights(conn, ini, ate)
    peso, prev = _mean(pesagens), _mean(_weights(conn, dates.shift(ini, -7), dates.shift(ini, -1)))
    sono = [r["minutos"] / 60 for r in conn.execute("SELECT minutos FROM sono WHERE data BETWEEN ? AND ?", (ini, ate))]
    up, n = _strength_moves(conn, ini, ate)
    w = {
        "ini": ini, "fim": fim, "em_andamento": aberta, "peso_medio": peso,
        "delta": round(peso - prev, 2) if peso is not None and prev is not None and (not aberta or len(pesagens) >= 3) else None,
        "kcal": _mean([day_totals(conn, d)["kcal"] for d in food]),
        "prot_gkg": _mean([prot_per_kg(conn, d) for d in food]),
        "sono_h": _mean(sono),
        "treinos": conn.execute("SELECT count(*) FROM treinos WHERE data BETWEEN ? AND ?", (ini, ate)).fetchone()[0],
        "volume_t": round(sum(volume_by_day(conn, ini, ate).values()) / 1000, 1),
        "forca_up": up, "forca_n": n, "dias_com_comida": len(food),
    }
    w["leitura"] = _reading(w)
    return w


def tracking_start(conn) -> str | None:
    """First day the user reported a meal or a weight. Apple Health and assessment history goes back further, but is not tracking."""
    return conn.execute("SELECT min(data) FROM (SELECT data FROM refeicoes WHERE origem='informado' "
                        "UNION SELECT data FROM pesos)").fetchone()[0]


def last_closed_week(conn, hoje: str) -> dict:
    seg = dates.monday(hoje)
    return _week(conn, dates.shift(seg, -7), dates.shift(seg, -1), hoje)


def weekly(conn, hoje: str, semanas: int) -> list[dict]:
    """Up to `semanas` calendar weeks, newest first: the current one, then back to the week tracking began."""
    inicio, seg, out = tracking_start(conn), dates.monday(hoje), []
    for i in range(semanas if inicio else 0):
        ini = dates.shift(seg, -7 * i)
        fim = dates.shift(ini, 6)
        if fim < inicio:
            break
        out.append(_week(conn, ini, fim, hoje))
    return out


def _fmt(x, nd=1):
    return f"{x:+.{nd}f}".replace(".", ",") if x is not None else "—"


FORCA_SUBINDO = 0.75  # share of exercises up that reads as strength going up; below it, strength is mixed
NOITES_CRITICAS = 3  # short nights in the window that turn the sleep chip red; fewer only warn


def _poucas_sessoes(moves) -> str:
    """Few sessions make the strength count a hint, and the chip says so."""
    ns = {len(s["comparaveis"]) for s in moves}
    if min(ns) > 3:
        return ""
    return f" ({ns.pop()} sessões cada)" if len(ns) == 1 else " (poucas sessões)"


def verdict(conn, hoje: str) -> dict:
    ini, fim = dates.shift(hoje, -14), dates.shift(hoje, -1)
    days = dates.span(ini, fim)
    # Food stops yesterday (today is incomplete); this morning's weigh-in and a logged workout are complete, so they end today.
    pesos = weighins(conn, dates.shift(hoje, -13), hoje)
    food = _food_days(conn, days)
    meio = dates.shift(hoje, -6)
    w1 = [kg for d, kg in pesos.items() if d < meio]
    w2 = [kg for d, kg in pesos.items() if d >= meio]
    if len(pesos) < 7 or len(food) < 7 or len(w1) < 2 or len(w2) < 2:
        falta_p = max(7 - len(pesos), max(0, 2 - len(w1)) + max(0, 2 - len(w2)))
        falta_c = max(0, 7 - len(food))
        partes = [f"{falta_p} pesagens" if falta_p else None, f"{falta_c} dias de alimentação" if falta_c else None]
        return {"titulo": "Coletando dados",
                "detalhe": "A primeira leitura sai com 7 pesagens (ao menos 2 em cada semana) e 7 dias de alimentação "
                           f"informada em 2 semanas. Faltam {' e '.join(p for p in partes if p)}.",
                "chips": []}
    delta = round(_mean(w2) - _mean(w1), 2)

    moves = [s for s in strength(conn, dates.shift(hoje, -28), hoje) if len(s["comparaveis"]) >= 2]
    ups = [s for s in moves if forca_subiu(s["comparaveis"])]
    downs = [s["exercicio"] for s in moves if not forca_subiu(s["comparaveis"])]

    meta = target_for(conn, hoje) or {}
    prot = _mean([day_totals(conn, d)["prot_g"] for d in food])
    curtas = conn.execute("SELECT count(*) FROM sono WHERE data BETWEEN ? AND ? AND minutos < 360", (ini, fim)).fetchone()[0]

    subindo = bool(moves) and len(ups) / len(moves) >= FORCA_SUBINDO
    if delta < 0 and subindo:
        titulo = "Peso caindo, força subindo."
    elif delta < 0 and moves:
        titulo = "Peso caindo, força oscilando."
    elif delta < 0:
        titulo = "Peso caindo."
    elif delta > 0.3:
        titulo = "Peso subindo."
    else:
        titulo = "Peso estável."

    detalhe = f"{_fmt(delta)} kg na média"
    detalhe += f"; força em alta em {len(ups)} de {len(moves)} exercícios." if moves else "."
    pmin = meta.get("prot_min")
    if prot is not None and pmin and prot < pmin:
        detalhe += f" Proteína média de {prot:.0f} g, abaixo da meta de {pmin:.0f} g."

    chips = []
    if moves:
        forca = {"nivel": "bom" if subindo else "atencao",
                 "texto": f"Força {len(ups)}/{len(moves)}{_poucas_sessoes(moves)}"}
        if downs:
            forca["detalhe"] = "Sem alta: " + ", ".join(d.lower() for d in downs)
        chips.append(forca)
    chips.append({"nivel": "bom" if delta <= 0 else "atencao", "texto": f"Peso {_fmt(delta)} kg / 2 sem"})
    if prot is not None:
        chips.append({"nivel": "atencao" if pmin and prot < pmin else "bom", "texto": f"Proteína {prot:.0f} g/dia"})
    if not sono_recente(conn, hoje):
        chips.append({"nivel": "sem_dados", "texto": "Sono sem dados"})
    elif curtas:
        chips.append({"nivel": "critico" if curtas >= NOITES_CRITICAS else "atencao",
                      "texto": f"{curtas} {'noite' if curtas == 1 else 'noites'} < 6 h"})
    else:
        chips.append({"nivel": "bom", "texto": "Sono ok"})
    return {"titulo": titulo, "detalhe": detalhe, "chips": chips}
