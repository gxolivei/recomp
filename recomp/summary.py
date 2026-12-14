"""Post-entry summary: everything Claude needs to answer the user after a record."""
from recomp import acoes, dates, estoque, plano, progressao, targets
from recomp.analytics import last_closed_week, verdict
from recomp.body import avg7, prot_per_kg, weighins
from recomp.doses import proximas
from recomp.food import day_totals
from recomp.training import ungrouped, volume_by_day


def _workouts(conn, data):
    vol = volume_by_day(conn, data, data).get(data, 0)
    rows = [dict(r) for r in conn.execute(
        "SELECT id, nome, inicio, duracao_min, fc_media, fc_max, kcal_ativas FROM treinos WHERE data=?", (data,))]
    return {"treinos": rows, "volume_kg": vol} if rows else None


def _progression(conn, data):
    """Next-session loads for the exercises trained that day, plus the week's volume per group."""
    trained = [r[0] for r in conn.execute(
        "SELECT DISTINCT s.exercicio FROM series s JOIN treinos t ON t.id = s.treino_id WHERE t.data=?", (data,))]
    if not trained:
        return None
    r = progressao.recomendar(conn, data, trained)
    def outras(e):  # the same machine in another workout, with other reps
        return [{"treino": p["treino"], "acao": p["proxima"]["acao"], "carga": p["proxima"]["carga"],
                 "reps_alvo": p["proxima"]["reps_alvo"]} for p in e["prescricoes"][:-1]]
    return {"exercicios": [{"exercicio": e["exercicio"], "grupo": e["grupo"], "passo_fonte": e["passo_fonte"],
                            "evolucao": e["evolucao"], **e["proxima"],
                            **({"outras_prescricoes": outras(e)} if len(e["prescricoes"]) > 1 else {})}
                           for e in r["exercicios"]], "volume": r["volume"]}


def _warnings(itens):
    out = [f"rótulo divergente em {i['item']}" for i in itens if i["nota"] and "rótulo declara" in i["nota"]]
    est = sum(1 for i in itens if i["fonte"] == "estimativa" or i["confianca"] == "baixa")
    if est:
        out.append(f"estimativas no dia: {est} itens")
    return out


def _estoque(sit):
    """What is running out (for the chat) and the shopping list."""
    nome = lambda x: x["nome_curto"][:1].upper() + x["nome_curto"][1:]
    acabando = [{"nome": nome(x), "status": x["status"], "dias": x["dias"], "saldo": x["saldo"], "unidade": x["unidade"]}
                for x in [*sit["grupos"], *sit["itens"]] if x["status"] in ("acabou", "acabando")]
    return {"acabando": acabando, "lista_compras": sit["lista_compras"], "contado_em": sit["contado_em"]}


def resumo(conn, data: str) -> dict:
    t = day_totals(conn, data)
    itens = t.pop("itens")
    meta = targets.target_for(conn, data)
    faltam = None
    if meta:
        faltam = {"kcal": max(0, round((meta["kcal_min"] or 0) - t["kcal"])),
                  "prot_g": max(0, round((meta["prot_min"] or 0) - t["prot_g"])),
                  "gord_g": max(0, round((meta["gord_min"] or 0) - t["gord_g"]))}
    targets.evaluate(conn, data)
    sono = conn.execute("SELECT * FROM sono WHERE data=?", (data,)).fetchone()
    peso = weighins(conn, data, data).get(data)
    sit = estoque.situacao(conn, data)
    return {
        "data": data, "totais": t, "meta": meta, "faltam": faltam, "itens": itens,
        "fechamento": plano.fechamento(conn, data, t, meta),
        "treino": _workouts(conn, data),
        "progressao": _progression(conn, data),
        "sono": dict(sono) if sono else None,
        "peso": peso,
        "media7": avg7(conn, data),
        "prot_gkg": prot_per_kg(conn, data),
        "semana": last_closed_week(conn, data),
        "veredito": verdict(conn, data),
        "acoes": acoes.gerar(conn, data) if data >= dates.today() else [],
        "proposta_pendente": targets.pending(conn),
        "proximas_doses": proximas(conn, data),
        "avisos": _warnings(itens) + [f"exercício sem grupo muscular: {e}" for e in ungrouped(conn, data, data)]
                  + estoque.avisos(sit),
        "estoque": _estoque(sit),
    }
