"""How to close the day: one rule for the chat summary and the dashboard.

Only food at home counts (`estoque.disponivel`). Levers come from the catalog's `papel`, in this order:
one marmita (`refeicao`, least recently eaten first, not a flavor eaten or suggested today unless it is the only
one at home) per pending main meal; while protein is short, up to
`MAX_LANCHES` snacks (`lanche`, least recently eaten first, one per family: two kinds of tuna are not
variety); then the protein lever (`proteina`, eggs) for what is still missing; the fat lever (`gordura`) while
fat is under its floor; while calories are short, carbohydrate (`carboidrato`: banana, bread), then more fat,
then more of the protein lever (fruit and olive oil before protein past ~2.2 g/kg). Levers never
go past the calorie max, the protein max, a product's `max_dia` (default 1) or its stock; the main meals are
meals, not levers, and are not held to the protein max. A papel the day needed but had nothing at home goes in
`sem_estoque`.
"""
import math

from recomp import estoque

MAX_LANCHES = 2
# least recently eaten first (never eaten before anything eaten), then most protein
ULTIMA_VEZ = ("(SELECT max(data) FROM refeicoes WHERE produto_id=produtos.id) IS NOT NULL,"
              " (SELECT max(data) FROM refeicoes WHERE produto_id=produtos.id), prot_g DESC")
PRINCIPAIS = ("almoco", "jantar")


def _item(p, n):
    return {"produto_id": p["id"], "nome": p["nome"], "papel": p["papel"], "porcoes": n, "porcao_desc": p["porcao_desc"],
            **{k: round((p[k] or 0) * n, 1) for k in ("kcal", "prot_g", "gord_g")}}


def pendentes(conn, data: str) -> list[str]:
    """Main meals of the day with no record yet, in order."""
    return [r for r in PRINCIPAIS if not conn.execute(
        "SELECT 1 FROM refeicoes WHERE data=? AND refeicao=?", (data, r)).fetchone()]


def fechamento(conn, data: str, totais: dict, meta: dict | None) -> dict | None:
    """Suggested items to reach the day's minimums, and where the day would land with them."""
    if not meta:
        return None
    casa = estoque.disponivel(conn, data)
    proj = {k: totais[k] for k in ("kcal", "prot_g", "gord_g")}
    falta = lambda: {"prot_g": (meta["prot_min"] or 0) - proj["prot_g"], "kcal": (meta["kcal_min"] or 0) - proj["kcal"],
                     "gord_g": (meta["gord_min"] or 0) - proj["gord_g"]}
    room = lambda: (meta["kcal_max"] or meta["kcal_min"] or 0) - proj["kcal"]
    prot_room = lambda: meta["prot_max"] - proj["prot_g"] if meta.get("prot_max") else math.inf
    itens = []

    def em_casa(papel, order):
        rows = conn.execute(f"SELECT * FROM produtos WHERE papel=? ORDER BY {order}", (papel,)).fetchall()
        return [p for p in rows if math.floor(casa.get(p["id"], 0)) >= 1]

    def eaten_today(pid):
        return conn.execute("SELECT coalesce(sum(coalesce(porcoes, 1)), 0) FROM refeicoes WHERE data=? AND produto_id=?",
                            (data, pid)).fetchone()[0]

    def cap(p):  # portions a lever may still add: max_dia minus eaten and suggested, stock, protein max
        used = sum(x["porcoes"] for x in itens if x["produto_id"] == p["id"])
        max_dia = 1 if p["max_dia"] is None else p["max_dia"]
        n = min(max_dia - eaten_today(p["id"]) - used, math.floor(casa.get(p["id"], 0)) - used)
        if p["prot_g"]:
            n = min(n, math.floor(prot_room() / p["prot_g"]))
        return max(0, n)

    def take(p, n):
        if n <= 0:
            return
        same = next((x for x in itens if x["produto_id"] == p["id"]), None)
        add = _item(p, n)
        if same:
            itens[itens.index(same)] = _item(p, same["porcoes"] + n)
        else:
            itens.append(add)
        for k in proj:
            proj[k] += add[k]

    a_comer = pendentes(conn, data)
    for _ in a_comer:
        marmitas = [p for p in em_casa("refeicao", ULTIMA_VEZ)
                    if math.floor(casa[p["id"]]) - sum(x["porcoes"] for x in itens if x["produto_id"] == p["id"]) >= 1]
        if not marmitas:
            break
        # variety: a flavor already eaten or suggested today only when it is the only one at home
        main = next((p for p in marmitas if not eaten_today(p["id"])
                     and not any(x["produto_id"] == p["id"] for x in itens)), marmitas[0])
        if falta()["prot_g"] > 0 or falta()["kcal"] > (main["kcal"] or 0) / 2:
            take(main, 1)

    if falta()["prot_g"] > 0:
        feitos = conn.execute("SELECT count(*) FROM refeicoes r JOIN produtos p ON p.id = r.produto_id"
                              " WHERE r.data=? AND p.papel='lanche'", (data,)).fetchone()[0]
        lanches = em_casa("lanche", ULTIMA_VEZ)
        familias = {estoque.familia(r[0]) for r in conn.execute(  # snacks eaten today already count for variety
            "SELECT p.nome FROM refeicoes r JOIN produtos p ON p.id = r.produto_id WHERE r.data=? AND p.papel='lanche'",
            (data,))}
        for p in lanches:
            if falta()["prot_g"] <= 0 or feitos >= MAX_LANCHES:
                break
            if estoque.familia(p["nome"]) in familias or not p["prot_g"]:
                continue
            n = min(cap(p), math.ceil(falta()["prot_g"] / p["prot_g"]))
            if n > 0:
                take(p, n)
                familias.add(estoque.familia(p["nome"]))
                feitos += 1

    proteinas = em_casa("proteina", "prot_g DESC")
    for p in proteinas:
        if falta()["prot_g"] <= 0:
            break
        if p["prot_g"]:
            take(p, min(cap(p), math.ceil(falta()["prot_g"] / p["prot_g"])))

    gorduras = em_casa("gordura", "gord_g DESC")
    if falta()["gord_g"] > 0:
        for p in gorduras:
            if falta()["gord_g"] <= 0:
                break
            if p["gord_g"] and p["kcal"]:
                take(p, min(cap(p), math.ceil(falta()["gord_g"] / p["gord_g"]), int(room() // p["kcal"])))

    carbos = em_casa("carboidrato", "prot_g, kcal DESC")
    for p in [*carbos, *gorduras, *proteinas]:  # still short on energy: carbs, fat, then protein up to its max
        if falta()["kcal"] <= 0:
            break
        if p["kcal"]:
            take(p, min(cap(p), math.ceil(falta()["kcal"] / p["kcal"]), int(room() // p["kcal"])))

    f = {k: max(0, round(v)) for k, v in falta().items()}
    gaps = {"refeicao": bool(a_comer) and (f["prot_g"] > 0 or f["kcal"] > 0), "lanche": f["prot_g"] > 0,
            "proteina": f["prot_g"] > 0, "gordura": f["gord_g"] > 0}
    return {"itens": itens, "projecao": {k: round(v, 1) for k, v in proj.items()}, "falta_depois": f,
            "acima_max": meta["kcal_max"] is not None and proj["kcal"] > meta["kcal_max"],
            "sem_estoque": [p for p in estoque.sem_casa(conn, casa) if gaps[p]]}
