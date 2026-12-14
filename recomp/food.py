"""Food: label coherence, product scaling and day totals."""
from recomp.records import ValidationError

TOTAL_KEYS = ("kcal", "prot_g", "carb_g", "gord_g", "fibra_g", "sodio_mg")
SCALED = TOTAL_KEYS


def macro_kcal(prot, carb, gord, fibra=0) -> float:
    prot, carb, gord, fibra = (x or 0 for x in (prot, carb, gord, fibra))
    return (carb - fibra) * 4 + fibra * 2 + prot * 4 + gord * 9


def normalize_label(kcal_rotulo, prot, carb, gord, fibra) -> tuple[float, str | None]:
    """Keep the declared kcal unless it disagrees with the macros by more than 20%."""
    macro = macro_kcal(prot, carb, gord, fibra)
    if macro and abs(kcal_rotulo - macro) / macro > 0.20:
        return round(macro), f"rótulo declara {kcal_rotulo:g} kcal; macros somam {macro:.0f}"
    return kcal_rotulo, None


def _num(v):
    from recomp.records import parse_number
    return parse_number(v)


def _apply_label(data: dict, keep_label: bool) -> dict:
    if data.get("kcal_rotulo") in (None, ""):
        return data
    label = _num(data["kcal_rotulo"])
    kcal, nota = normalize_label(label, _num(data.get("prot_g")), _num(data.get("carb_g")),
                                 _num(data.get("gord_g")), _num(data.get("fibra_g")))
    data["kcal"] = kcal
    if nota:
        data["nota"] = f"{data['nota']} · {nota}" if data.get("nota") else nota
    if not keep_label:
        del data["kcal_rotulo"]
    return data


def normalize_produto(conn, data: dict) -> dict:
    return _apply_label(data, keep_label=True)


def normalize_refeicao(conn, data: dict) -> dict:
    data = _apply_label(data, keep_label=False)
    pid = data.get("produto_id")
    if pid and all(data.get(k) in (None, "") for k in ("kcal", "prot_g", "carb_g", "gord_g")):
        p = conn.execute("SELECT * FROM produtos WHERE id=?", (pid,)).fetchone()
        if p is None:
            raise ValidationError(f"produto {pid} não existe")
        n = _num(data.get("porcoes")) or 1
        for k in SCALED:
            if p[k] is not None:
                data[k] = round(p[k] * n, 2)
        data.setdefault("fonte", p["fonte"])
        data.setdefault("confianca", p["confianca"])
        if p["nota"] and "nota" not in data:
            data["nota"] = p["nota"]
    return data


def is_food_day(conn, data: str) -> bool:
    """A day counts as logged only if the user reported something; routine items alone do not."""
    return conn.execute("SELECT 1 FROM refeicoes WHERE data=? AND origem='informado' LIMIT 1", (data,)).fetchone() is not None


def day_totals(conn, data: str) -> dict:
    from recomp.routine import ensure_routine
    ensure_routine(conn, data)
    itens = [dict(r) for r in conn.execute(
        "SELECT id, hora, refeicao, item, qtd, kcal, prot_g, carb_g, gord_g, fibra_g, sodio_mg, origem, fonte,"
        " confianca, nota FROM refeicoes WHERE data=? ORDER BY coalesce(hora, CASE refeicao"
        " WHEN 'pre_treino' THEN '05' WHEN 'cafe' THEN '07' WHEN 'pos_treino' THEN '08' WHEN 'almoco' THEN '12'"
        " WHEN 'lanche' THEN '16' WHEN 'jantar' THEN '20' ELSE '99' END), id", (data,))]
    totals = {k: round(sum(i[k] or 0 for i in itens), 1) for k in TOTAL_KEYS}
    totals["itens"] = itens
    return totals
