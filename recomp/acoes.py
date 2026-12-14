"""What to do now: the one list behind the dashboard and the chat.

At most `MAX_ACOES`, by priority: dose due, the day's targets, training, shopping, missing data. Everything is
derived from the records, so an action disappears by itself once what it asks for has been registered.
"""
from recomp import dates, estoque, plano, progressao, training
from recomp.body import SONO_RECENTE_DIAS, dias_sem_sono, weighins
from recomp.doses import proximas
from recomp.food import day_totals
from recomp.targets import target_for

MAX_ACOES = 3
VERBO = {"almoco": "Almoce", "jantar": "Jante"}


def _acao(tipo, titulo, motivo):
    return {"tipo": tipo, "titulo": titulo, "motivo": motivo}


def _lower(s):
    return s[:1].lower() + s[1:]


def _cap(s):
    return s[:1].upper() + s[1:]


def _inteiro(x):
    return f"{x:,.0f}".replace(",", ".")


def _dose(conn, hoje):
    devidas = [p for p in proximas(conn, hoje) if p["proxima"] and p["proxima"] <= hoje]
    if not devidas:
        return []
    nomes = " e ".join(p["nome"].split()[0].lower() for p in devidas)
    desde = min(p["proxima"] for p in devidas)
    motivo = "Prevista para hoje" if desde == hoje else f"Atrasada desde {desde[8:]}/{desde[5:7]}"
    return [_acao("dose", f"Aplique a dose de {nomes}", motivo)]


def _meta(conn, hoje):
    meta = target_for(conn, hoje)
    if not meta:
        return []
    t = day_totals(conn, hoje)
    prot, kcal = round((meta["prot_min"] or 0) - t["prot_g"]), round((meta["kcal_min"] or 0) - t["kcal"])
    partes = [*([f"~{prot} g de proteína"] if prot > 0 else []), *([f"~{_inteiro(kcal)} kcal"] if kcal > 0 else [])]
    if not partes:
        return []
    motivo = f"Faltam {' e '.join(partes)} hoje"
    fecha = plano.fechamento(conn, hoje, t, meta)
    itens = fecha["itens"]
    marmita = next((i for i in itens if i["papel"] == "refeicao"), None)
    a_comer = plano.pendentes(conn, hoje)
    if a_comer and marmita:
        return [_acao("meta", f"{VERBO[a_comer[0]]} a marmita de {estoque.descricao(marmita['nome'])}", motivo)]
    if not itens:  # empty also means every lever hit its daily limit: only a real lack of food is a shopping action
        return [_acao("meta", "Compre comida para fechar o dia", motivo)] if fecha["sem_estoque"] else []
    i = next(x for x in itens if x["papel"] != "refeicao")
    return [_acao("meta", f"Complete com {_lower(estoque.descricao(i['nome']))}",
                  f"{i['porcoes']:g} × {i['porcao_desc'] or 'porção'}. {motivo}")]


def _treino(conn, hoje):
    """A load to bring down in the next workout of the rotation, while today has not been trained yet. An exercise
    in two workouts has one prescription per workout: only the next workout's counts."""
    if conn.execute("SELECT 1 FROM treinos WHERE data=?", (hoje,)).fetchone():
        return []
    proximo = training.proximo_treino(conn, hoje)
    reduzir = [(p, e["exercicio"]) for e in progressao.recomendar(conn, hoje)["exercicios"] for p in e["prescricoes"]
               if p["treino"] == proximo and p["proxima"]["acao"] == "reduzir"]
    if not reduzir:
        return []
    p, ex = reduzir[0]
    carga = f"{p['proxima']['carga']:g}".replace(".", ",")
    outros = len(reduzir) - 1
    mais = f" E mais {outros} {'exercício' if outros == 1 else 'exercícios'}." if outros else ""
    return [_acao("treino", f"No treino {proximo}, reduza {ex} para {carga} kg", p["proxima"]["motivo"] + mais)]


def _estado(x):
    return "acabou" if x["status"] == "acabou" else estoque.fmt_dias(x["dias"])


def _compras(conn, hoje):
    falta = estoque.faltando(estoque.situacao(conn, hoje))
    if not falta:
        return []
    marmitas = next((x for x in falta if x.get("grupo")), None)
    outros = [f"{_lower(x['nome_curto'])} ({_estado(x)})" for x in falta if x is not marmitas]
    if marmitas:
        motivo = "Acabaram" if marmitas["status"] == "acabou" else \
            f"Restam {marmitas['saldo']:g}, o que dá {estoque.fmt_dias(marmitas['dias'])}"
        return [_acao("compras", "Peça mais marmitas", motivo + (f". Também: {', '.join(outros)}" if outros else ""))]
    nomes = [_lower(x["nome_curto"]) for x in falta[:3]]
    titulo = " e ".join(filter(None, [", ".join(nomes[:-1]), nomes[-1]]))
    return [_acao("compras", f"Compre {titulo}", _cap(", ".join(outros)))]


def _dados(conn, hoje):
    out = []
    if not weighins(conn, hoje, hoje):
        out.append(_acao("dados", "Envie o peso da manhã", "Sem pesagem hoje"))
    n = dias_sem_sono(conn, hoje)
    if n is None or n >= SONO_RECENTE_DIAS:
        out.append(_acao("dados", "Envie o print de sono do Apple Health",
                         "Ainda sem dados de sono" if n is None else f"Sem dados há {n} dias"))
    return out


def gerar(conn, hoje: str) -> list[dict]:
    return [*_dose(conn, hoje), *_meta(conn, hoje), *_treino(conn, hoje), *_compras(conn, hoje),
            *_dados(conn, hoje)][:MAX_ACOES]
