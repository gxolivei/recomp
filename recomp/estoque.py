"""Food at home: stock movements and the balance derived from them and from what was eaten.

Nothing here stores a balance. A product's history starts at its latest count (or, never counted, at its
first movement); purchases and losses after that add or subtract, and every `refeicoes` row of the product
after it subtracts. Events are ordered by (data, criado_em); a tie with the anchor counts as before it. A count
is taken after that day's routine: routine rows of the count's day never subtract from it, however late they
were materialized (a workout logged in the afternoon brings the morning pre-workout with it).
"""
import math
import re
from datetime import date

from recomp import dates
from recomp.records import ValidationError, parse_number

AVISO_DIAS = 3         # replenishing takes 1–2 days + 1 day of slack
JANELA = 14            # days of consumption behind the rate
COBERTURA_COMPRA = 7   # a suggested purchase covers this many days
MARMITAS_DIA = 2       # lunch and dinner: the plan's rate, whatever the last two weeks happened to be
ALERTA = ("acabou", "acabando")
PAPEIS = ("refeicao", "lanche", "proteina", "gordura")  # plan levers whose absence goes on the shopping list
CATEGORIA = {"lanche": "lanches", "proteina": "proteina", "gordura": "gordura"}
ROTULO = {"lanche": "Lanche de proteína", "proteina": "Proteína", "gordura": "Gordura"}
EATEN = "coalesce(porcoes, 1)"  # a meal with produto_id and no porcoes is one portion (food.normalize_refeicao)


def normalize_movimento(conn, data: dict) -> dict:
    """`embalagens` → `porcoes` with the product's portions per package; portions never negative."""
    if "embalagens" in data:
        n = parse_number(data.pop("embalagens"))
        p = conn.execute("SELECT porcoes_embalagem FROM produtos WHERE id=?", (data.get("produto_id"),)).fetchone()
        if p is None or p["porcoes_embalagem"] is None:
            raise ValidationError(f"produto {data.get('produto_id')} sem porcoes_embalagem: informe porcoes")
        data["porcoes"] = n * p["porcoes_embalagem"]
    if parse_number(data.get("porcoes")) is not None and parse_number(data["porcoes"]) < 0:
        raise ValidationError("porcoes não pode ser negativo")
    return data


def _anchor(conn, pid):
    """(anchor movement, base, anchor counts as a movement itself) or (None, None, None) if never moved."""
    a = conn.execute("SELECT * FROM estoque WHERE produto_id=? AND tipo='contagem'"
                     " ORDER BY data DESC, criado_em DESC, id DESC LIMIT 1", (pid,)).fetchone()
    if a:
        return a, a["porcoes"], False
    a = conn.execute("SELECT * FROM estoque WHERE produto_id=? ORDER BY data, criado_em, id LIMIT 1", (pid,)).fetchone()
    return (a, 0.0, True) if a else (None, None, None)


def saldo(conn, produto_id: int) -> float | None:
    """Raw balance in portions (negative when more was eaten than counted); None if the product is not tracked."""
    a, base, own = _anchor(conn, produto_id)
    if a is None:
        return None
    k = {"p": produto_id, "d": a["data"], "c": a["criado_em"], "id": a["id"]}
    after = "(data > :d OR (data = :d AND criado_em > :c))"
    if a["tipo"] == "contagem":
        after = "(data > :d OR (data = :d AND criado_em > :c AND origem <> 'rotina'))"
    mov_after = "(data > :d OR (data = :d AND (criado_em > :c OR (criado_em = :c AND id > :id))))"
    cond = f"({mov_after} OR id = :id)" if own else mov_after
    moved = conn.execute("SELECT coalesce(sum(CASE tipo WHEN 'compra' THEN porcoes WHEN 'descarte' THEN -porcoes"
                         f" ELSE 0 END), 0) FROM estoque WHERE produto_id=:p AND {cond}", k).fetchone()[0]
    eaten = conn.execute(f"SELECT coalesce(sum({EATEN}), 0) FROM refeicoes WHERE produto_id=:p AND {after}",
                         k).fetchone()[0]
    return base + moved - eaten


def _materialize(conn, hoje: str) -> None:
    """The routine counts as eaten only once materialized; do it for every day stock or rate looks at."""
    from recomp.routine import ensure_routine
    first = conn.execute("SELECT min(data) FROM estoque").fetchone()[0]
    ini = min(first, dates.shift(hoje, -(JANELA - 1))) if first else dates.shift(hoje, -(JANELA - 1))
    for d in dates.span(ini, hoje):
        ensure_routine(conn, d)


def _in(ids):
    return ",".join("?" * len(ids))


def _ritmo(conn, ids: list[int], hoje: str) -> float:
    """Portions per day over the last 14 days, or since these products were first eaten if that is sooner."""
    ini = dates.shift(hoje, -(JANELA - 1))
    total = conn.execute(f"SELECT coalesce(sum({EATEN}), 0) FROM refeicoes WHERE produto_id IN ({_in(ids)})"
                         " AND data BETWEEN ? AND ?", (*ids, ini, hoje)).fetchone()[0]
    first = conn.execute(f"SELECT min(data) FROM refeicoes WHERE produto_id IN ({_in(ids)}) AND data <= ?",
                         (*ids, hoje)).fetchone()[0]
    if not first:
        return 0.0
    return total / min(JANELA, (date.fromisoformat(hoje) - date.fromisoformat(first)).days + 1)


def _recent(conn, ids: list[int], hoje: str) -> bool:
    eaten = conn.execute(f"SELECT 1 FROM refeicoes WHERE produto_id IN ({_in(ids)}) AND data BETWEEN ? AND ? LIMIT 1",
                         (*ids, dates.shift(hoje, -(JANELA - 1)), hoje)).fetchone()
    return bool(eaten) or _in_routine(conn, ids)


def _in_routine(conn, ids: list[int]) -> bool:
    return conn.execute(f"SELECT 1 FROM rotina WHERE ativo=1 AND produto_id IN ({_in(ids)}) LIMIT 1",
                        ids).fetchone() is not None


def _status(s: float, dias: float | None, recent: bool) -> str:
    if s <= 0:
        return "acabou" if recent else "parado"
    return "acabando" if dias is not None and dias <= AVISO_DIAS else "ok"


def _dias(s: float, r: float) -> float | None:
    return round(s / r, 1) if r else None


def descricao(nome: str) -> str:
    """'Marmitas X — frango ao curry, grão de bico (vagem)' → 'frango ao curry, grão de bico'."""
    return re.sub(r"\s*\(.*\)$", "", nome.split(" — ", 1)[-1]).strip()


def nome_curto(nome: str) -> str:
    """'Marmitas X — frango ao curry, grão de bico (vagem)' → 'frango ao curry'."""
    return descricao(nome).split(",")[0].strip()


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def familia(nome: str) -> str:
    """'Atum em pedaços natural' and 'Atum sólido natural' are the same kind of food."""
    return (nome_curto(nome) or nome).split()[0].lower()


def sem_casa(conn, casa: dict[int, float]) -> list[str]:
    """Plan levers with products in the catalog but not one whole portion of any of them at home.

    The one rule behind both the plan's `sem_estoque` and the shopping list's "em falta" lines.
    """
    out = []
    for papel in PAPEIS:
        ids = [r[0] for r in conn.execute("SELECT id FROM produtos WHERE papel=?", (papel,))]
        if ids and not any(math.floor(casa.get(i, 0)) >= 1 for i in ids):
            out.append(papel)
    return out


def _rotulo(conn, papel: str) -> str:
    """'Marmitas', or e.g. 'Lanche de proteína (iogurte, queijo, atum)' from the catalog."""
    if papel == "refeicao":
        return "Marmitas"
    fams = []
    for (nome,) in conn.execute("SELECT nome FROM produtos WHERE papel=? ORDER BY id", (papel,)):
        if familia(nome) not in fams:
            fams.append(familia(nome))
    return f"{ROTULO[papel]} ({', '.join(fams)})"


def _item(conn, p, hoje: str) -> dict:
    raw = saldo(conn, p["id"])
    s = round(max(0.0, raw), 1)
    r = _ritmo(conn, [p["id"]], hoje)
    last = {t: conn.execute("SELECT max(data) FROM estoque WHERE produto_id=? AND tipo=?", (p["id"], t)).fetchone()[0]
            for t in ("compra", "contagem")}
    cat = CATEGORIA.get(p["papel"]) or ("rotina" if _in_routine(conn, [p["id"]]) else "outros")
    return {"produto_id": p["id"], "nome": p["nome"], "nome_curto": nome_curto(p["nome"]), "papel": p["papel"],
            "categoria": cat, "unidade": p["unidade"], "embalagem_desc": p["embalagem_desc"],
            "porcoes_embalagem": p["porcoes_embalagem"], "saldo": s, "inconsistente": raw < 0,
            "ritmo": round(r, 2), "dias": _dias(s, r), "status": _status(s, _dias(s, r), _recent(conn, [p["id"]], hoje)),
            "ultima_compra": last["compra"], "ultima_contagem": last["contagem"]}


def _compra(nome: str, x: dict, papel: str | None, unidade_fallback: str = "porções") -> dict:
    """A shopping-list line, with how much to buy for a week of coverage."""
    falta = x["ritmo"] * COBERTURA_COMPRA - x["saldo"]
    pe = x.get("porcoes_embalagem")
    sugerido = None
    if x["ritmo"]:
        sugerido = max(1, math.ceil(falta / pe) if pe else math.ceil(falta))
    unidade = x.get("embalagem_desc") if pe and x.get("embalagem_desc") else (x.get("unidade") or unidade_fallback)
    return {"nome": nome, "status": x["status"], "dias": x["dias"], "sugerido": sugerido, "unidade": unidade,
            "papel": papel}


def faltando(sit: dict) -> list[dict]:
    """What actually needs buying: marmitas first, then products with no sibling of the same family at home."""
    def coberto(x):
        return any(o is not x and familia(o["nome"]) == familia(x["nome"]) and o["status"] == "ok" and o["saldo"] >= 1
                   for o in sit["itens"])
    return [*(g for g in sit["grupos"] if g["status"] in ALERTA),
            *(i for i in sit["itens"] if i["status"] in ALERTA and not coberto(i))]


def situacao(conn, hoje: str) -> dict:
    """Every tracked product with balance, rate, coverage and status; the marmitas group; the shopping list."""
    _materialize(conn, hoje)
    prods = conn.execute("SELECT * FROM produtos WHERE id IN (SELECT DISTINCT produto_id FROM estoque)"
                         " ORDER BY id").fetchall()
    itens, sabores = [], []
    for p in prods:
        (sabores if p["papel"] == "refeicao" else itens).append(_item(conn, p, hoje))
    grupos = []
    if sabores:
        ids = [s["produto_id"] for s in sabores]
        s = round(sum(x["saldo"] for x in sabores), 1)
        r = max(_ritmo(conn, ids, hoje), MARMITAS_DIA)
        grupos.append({"grupo": "marmitas", "nome_curto": "Marmitas", "saldo": s, "ritmo": round(r, 2),
                       "dias": _dias(s, r), "status": _status(s, _dias(s, r), _recent(conn, ids, hoje)),
                       "unidade": "un.", "sabores": sabores})
    falta = faltando({"grupos": grupos, "itens": itens})
    lista = [_compra("Marmitas", g, "refeicao", "un.") for g in falta if g.get("grupo")]
    lista += [_compra(_cap(i["nome_curto"]), i, i["papel"]) for i in falta if not i.get("grupo")]
    casa = {x["produto_id"]: x["saldo"] for x in [*itens, *sabores]}
    for papel in sem_casa(conn, casa):
        if papel not in {c["papel"] for c in lista}:
            lista.append({"nome": _rotulo(conn, papel), "status": "faltando", "dias": None, "sugerido": None,
                          "unidade": None, "papel": papel})
    lista.sort(key=lambda c: (c["status"] == "acabando", c["dias"] if c["dias"] is not None else 0))
    contado = conn.execute("SELECT max(data) FROM estoque WHERE tipo='contagem'").fetchone()[0]
    return {"itens": itens, "grupos": grupos, "lista_compras": lista, "contado_em": contado}


def disponivel(conn, hoje: str) -> dict[int, float]:
    """Tracked products with something at home: {produto_id: portions}."""
    _materialize(conn, hoje)
    out = {}
    for (pid,) in conn.execute("SELECT DISTINCT produto_id FROM estoque").fetchall():
        s = saldo(conn, pid)
        if s and s > 0:
            out[pid] = s
    return out


def fmt_dias(d: float) -> str:
    n = f"{d:.1f}".rstrip("0").rstrip(".").replace(".", ",")
    return f"~{n} {'dia' if d < 2 else 'dias'}"


def avisos(sit: dict) -> list[str]:
    """One line per stock alert, for the chat summary."""
    out = []
    for x in faltando(sit):
        nome = _cap(x["nome_curto"])
        if x["status"] == "acabou":
            out.append(f"estoque: {nome} acabou")
        elif x["status"] == "acabando":
            out.append(f"estoque: {nome} {fmt_dias(x['dias'])}")
    for x in [*sit["itens"], *(s for g in sit["grupos"] for s in g["sabores"])]:
        if x["inconsistente"]:
            out.append(f"estoque: {_cap(x['nome_curto'])} com consumo maior que o estoque — confirmar contagem")
    return out
