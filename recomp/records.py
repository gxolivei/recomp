"""Generic record registry: the single write path for every record type."""
import json
import math
import re
import sqlite3
from dataclasses import dataclass, field

from recomp import attachments, dates

FONTES = {"rotulo", "estimativa", "apple_health", "app_academia", "laudo", "avaliacao", "prescricao", "informado"}
CONFIANCAS = {"alta", "media", "baixa"}
PROV = ("fonte", "confianca", "anexo_id", "nota")
GRUPOS = ("Peito", "Costas", "Ombros", "Bíceps", "Tríceps", "Antebraço", "Quadríceps", "Posterior de coxa",
          "Glúteos", "Adutores", "Panturrilha", "Abdômen")  # display order on the dashboard


class ValidationError(ValueError):
    pass


@dataclass
class Child:
    table: str
    fk: str
    required: tuple
    fields: tuple
    numeric: tuple = ()
    enums: dict = field(default_factory=dict)


@dataclass
class RecordType:
    table: str
    key: str  # primary key column ("id" or "data")
    required: tuple
    fields: tuple
    numeric: tuple = ()
    prov: bool = True
    enums: dict = field(default_factory=dict)
    child: tuple = ()  # (input key, Child)
    defaults: dict = field(default_factory=dict)
    json_fields: tuple = ()  # stored as JSON text, decoded by list_records


PADROES = ("empurrar_pernas", "extensao_joelho", "flexao_joelho", "puxada", "remada", "supino", "desenvolvimento",
           "elevacao_braco", "abducao_aducao", "panturrilha", "abdominal", "elevacao_pernas", "rosca", "triceps",
           "extensao_quadril")  # one animation each in web/app/tecnica.js

MACROS = ("kcal", "prot_g", "carb_g", "gord_g", "fibra_g", "sodio_mg")

RECORD_TYPES = {
    "produto": RecordType("produtos", "id", ("nome",),
                          ("nome", "marca", "porcao_desc", *MACROS, "kcal_rotulo", "papel",
                           "embalagem_desc", "porcoes_embalagem", "unidade", "max_dia"),
                          (*MACROS, "kcal_rotulo", "porcoes_embalagem", "max_dia"),
                          enums={"papel": {"refeicao", "lanche", "proteina", "gordura", "carboidrato"}}),
    "refeicao": RecordType("refeicoes", "id", ("data", "item"),
                           ("data", "hora", "refeicao", "item", "qtd", "produto_id", "porcoes", *MACROS,
                            "origem", "rotina_id", "criado_em"),
                           ("porcoes", *MACROS), enums={"origem": {"informado", "rotina"}},
                           defaults={"origem": "informado"}),
    "rotina": RecordType("rotina", "id", ("nome", "produto_id", "dias"),
                         ("nome", "produto_id", "porcoes", "refeicao", "hora", "dias", "ativo", "inicio"),
                         ("porcoes",), prov=False, enums={"dias": {"diario", "treino"}},
                         defaults={"porcoes": 1, "ativo": 1}),
    "peso": RecordType("pesos", "data", ("data", "kg"), ("data", "kg"), ("kg",)),
    "sono": RecordType("sono", "data", ("data", "minutos"),
                       ("data", "minutos", "nota_qualidade", "deitou", "acordou"), ("minutos", "nota_qualidade")),
    "atividade": RecordType("atividade", "data", ("data",),
                            ("data", "kcal_ativas", "exercicio_min", "em_pe_h"),
                            ("kcal_ativas", "exercicio_min", "em_pe_h")),
    "treino": RecordType("treinos", "id", ("data", "nome"),
                         ("data", "nome", "inicio", "duracao_min", "fc_media", "fc_max", "kcal_ativas", "professor"),
                         ("duracao_min", "fc_media", "fc_max", "kcal_ativas"),
                         child=("series", Child("series", "treino_id", ("exercicio",),
                                                ("exercicio", "ordem", "reps", "reps_texto", "carga_kg", "obs",
                                                 "falha", "substitui"),
                                                ("ordem", "reps", "carga_kg"), {"falha": {0, 1}}))),
    "serie": RecordType("series", "id", ("exercicio",),
                        ("treino_id", "exercicio", "ordem", "reps", "reps_texto", "carga_kg", "obs", "falha",
                         "cliente_id", "substitui"),
                        ("ordem", "reps", "carga_kg"), prov=False, enums={"falha": {0, 1}}),
    "pulo": RecordType("treino_pulos", "id", ("treino_id", "exercicio"), ("treino_id", "exercicio"), prov=False),
    "tecnica": RecordType("tecnicas", "exercicio", ("exercicio", "padrao"),
                          ("exercicio", "padrao", "musculos", "cadencia", "passos", "erros", "posicoes",
                           "ajuste_maquina"), prov=False, enums={"padrao": set(PADROES)},
                          json_fields=("musculos", "passos", "erros", "posicoes")),
    "nota": RecordType("exercicio_notas", "id", ("exercicio", "texto"), ("exercicio", "data", "texto"), prov=False),
    "exercicio": RecordType("exercicios", "nome", ("nome", "grupo"),
                            ("nome", "grupo", "passo_kg", "descanso_s"), ("passo_kg", "descanso_s"),
                            prov=False,
                            enums={"grupo": set(GRUPOS)}),
    "avaliacao": RecordType("avaliacoes", "id", ("data",),
                            ("data", "peso_kg", "imc", "gord_pct", "gord_kg", "magra_kg", "ossea_kg",
                             "residual_kg", "muscular_kg", "rcq", "conicidade"),
                            ("peso_kg", "imc", "gord_pct", "gord_kg", "magra_kg", "ossea_kg", "residual_kg",
                             "muscular_kg", "rcq", "conicidade"),
                            child=("medidas", Child("medidas", "avaliacao_id", ("tipo", "local", "valor"),
                                                    ("tipo", "local", "valor", "unidade"), ("valor",),
                                                    {"tipo": {"perimetro", "dobra"}}))),
    "exame": RecordType("exames", "id", ("data", "analito"),
                        ("data", "analito", "valor_num", "valor_texto", "unidade", "referencia", "laboratorio"),
                        ("valor_num",)),
    "protocolo": RecordType("protocolo", "id", ("nome",),
                            ("nome", "dose", "frequencia", "intervalo_dias", "horario", "inicio", "fim", "prescritor"),
                            ("intervalo_dias",)),
    "dose": RecordType("doses", "id", ("protocolo_id", "data"), ("protocolo_id", "data")),
    "meta": RecordType("metas", "id", ("vigente_desde",),
                       ("vigente_desde", "kcal_min", "kcal_max", "prot_min", "prot_max", "gord_min", "sono_h", "motivo"),
                       ("kcal_min", "kcal_max", "prot_min", "prot_max", "gord_min", "sono_h"), prov=False),
    "ficha": RecordType("fichas", "id", ("treino",), ("treino", "criado_em"), prov=False,
                        child=("exercicios", Child("ficha_exercicios", "ficha_id", ("exercicio", "series"),
                                                   ("ordem", "exercicio", "series", "carga_kg"),
                                                   ("ordem", "series", "carga_kg")))),
    "estoque": RecordType("estoque", "id", ("data", "produto_id", "tipo", "porcoes"),
                          ("data", "criado_em", "produto_id", "tipo", "porcoes"), ("porcoes",),
                          enums={"tipo": {"compra", "descarte", "contagem"}}),
}

DATE_FIELDS = {"data", "vigente_desde"}
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^\d{2}:\d{2}$")
CADENCIA_RE = re.compile(r"^\d{1,2}-\d{1,2}-\d{1,2}-\d{1,2}$")


def parse_number(v):
    """Number from int/float/str, accepting the pt-BR decimal comma. Empty → None."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        raise ValidationError(f"número inválido: {v!r}")
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        raise ValidationError(f"número inválido: {v!r}") from None


def _rtype(tipo: str) -> RecordType:
    if tipo not in RECORD_TYPES:
        raise ValidationError(f"tipo desconhecido: {tipo} (válidos: {', '.join(RECORD_TYPES)})")
    return RECORD_TYPES[tipo]


def _clean(values: dict, allowed: tuple, numeric: tuple, enums: dict, required: tuple, partial: bool,
           json_fields: tuple = ()) -> dict:
    unknown = set(values) - set(allowed)
    if unknown:
        raise ValidationError(f"campos desconhecidos: {', '.join(sorted(unknown))}")
    if not partial:
        missing = [f for f in required if values.get(f) in (None, "")]
        if missing:
            raise ValidationError(f"campos obrigatórios ausentes: {', '.join(missing)}")
    out = {}
    for k, v in values.items():
        if isinstance(v, (list, dict)) and k not in json_fields:
            raise ValidationError(f"{k} deve ser um valor simples, não uma lista ou objeto")
        if k in numeric:
            v = parse_number(v)
        elif k in enums and v is not None and v not in enums[k]:
            raise ValidationError(f"{k} inválido: {v!r} (válidos: {', '.join(map(str, sorted(enums[k])))})")
        elif k in DATE_FIELDS and v is not None and not DATE_RE.match(str(v)):
            raise ValidationError(f"{k} deve ser AAAA-MM-DD: {v!r}")
        elif k == "hora" and v not in (None, "") and not TIME_RE.match(str(v)):
            raise ValidationError(f"hora deve ser HH:MM: {v!r}")
        elif k == "cadencia" and v not in (None, "") and not CADENCIA_RE.match(str(v)):
            raise ValidationError(f"cadencia deve ser excêntrica-pausa-concêntrica-topo em segundos, ex. 3-1-1-0: {v!r}")
        out[k] = v
    return out


def _prepare(conn, rt: RecordType, data: dict, partial: bool) -> tuple[dict, list | None]:
    data = dict(data)
    children = None
    if rt.child and rt.child[0] in data:
        children = data.pop(rt.child[0])
        if not isinstance(children, list):
            raise ValidationError(f"{rt.child[0]} deve ser uma lista")
    anexo = data.pop("anexo", None)
    allowed = rt.fields + (PROV if rt.prov else ())
    enums = dict(rt.enums)
    required = rt.required
    if rt.prov:
        enums.update(fonte=FONTES, confianca=CONFIANCAS)
        required = required + ("fonte", "confianca")
    row = _clean(data, allowed, rt.numeric, enums, required, partial, rt.json_fields)
    for k in rt.json_fields:
        if k in row and row[k] is not None:
            row[k] = _json_text(k, row[k])
    if anexo:
        row["anexo_id"] = attachments.store(conn, anexo, rt.table)
    return row, children


def _json_text(campo: str, v) -> str:
    """A JSON field holds a list or an object: given as one (or as its JSON text), stored as JSON text."""
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise ValidationError(f"{campo} deve ser JSON (lista ou objeto): {v[:40]!r}") from None
    if not isinstance(v, (list, dict)):
        raise ValidationError(f"{campo} deve ser uma lista ou um objeto JSON")
    return json.dumps(v, ensure_ascii=False)


def _insert_children(conn, rt: RecordType, parent_id, children: list):
    ch = rt.child[1]
    for c in children:
        crow = _clean(c, ch.fields, ch.numeric, ch.enums, ch.required, partial=False)
        crow[ch.fk] = parent_id
        cols = ", ".join(crow)
        conn.execute(f"INSERT INTO {ch.table} ({cols}) VALUES ({', '.join('?' * len(crow))})", tuple(crow.values()))


def _normalizer(tipo: str):
    from recomp import estoque, food
    return {"produto": food.normalize_produto, "refeicao": food.normalize_refeicao,
            "estoque": estoque.normalize_movimento, "serie": _normalize_serie, "ficha": _normalize_ficha}.get(tipo)


def _normalize_serie(conn, data: dict) -> dict:
    """data+nome (inputs only) → treino_id, creating the day's treino when there is none."""
    day, nome = data.pop("data", None), data.pop("nome", None)
    if "treino_id" in data and data["treino_id"] not in (None, ""):
        return data
    if not day or not nome:
        raise ValidationError("série precisa de treino_id ou data + nome do treino")
    if not DATE_RE.match(str(day)):
        raise ValidationError(f"data deve ser AAAA-MM-DD: {day!r}")
    row = conn.execute("SELECT id FROM treinos WHERE data=? AND nome=? ORDER BY id", (day, nome)).fetchone()
    data["treino_id"] = row["id"] if row else add(conn, "treino", {"data": day, "nome": nome,
                                                                    "fonte": "informado", "confianca": "alta"})
    return data


FICHA_SERIES = (1, 10)


def _normalize_ficha(conn, data: dict) -> dict:
    """A ficha's exercise list: in order, every exercise in the catalog, 1–10 sets (3 by default), never empty."""
    if "exercicios" not in data:
        if "id" in data or "treino" not in data:  # an edit without the list keeps it
            return data
        raise ValidationError("ficha precisa de exercicios: [{\"exercicio\":…, \"series\":…}]")
    exs = data["exercicios"]
    if not isinstance(exs, list) or not exs:
        raise ValidationError("ficha precisa de ao menos um exercício")
    cat = {r["nome"] for r in conn.execute("SELECT nome FROM exercicios")}
    out, vistos = [], set()
    for i, e in enumerate(exs, 1):
        if not isinstance(e, dict) or not isinstance(e.get("exercicio"), str) or not e["exercicio"].strip():
            raise ValidationError("cada exercício da ficha precisa de \"exercicio\" (o nome)")
        nome = e["exercicio"]
        if nome not in cat:
            raise ValidationError(f"exercício não cadastrado: {nome} (cadastre com add exercicio)")
        if nome in vistos:
            raise ValidationError(f"exercício repetido na ficha: {nome}")
        vistos.add(nome)
        n = parse_number(e.get("series"))
        n = 3 if n is None else n
        if not math.isfinite(n) or n != int(n) or not FICHA_SERIES[0] <= n <= FICHA_SERIES[1]:
            raise ValidationError(f"séries de {nome} devem ser de {FICHA_SERIES[0]} a {FICHA_SERIES[1]}: {e.get('series')!r}")
        kg = parse_number(e.get("carga_kg"))
        if kg is not None and (not math.isfinite(kg) or kg < 0):
            raise ValidationError(f"carga de {nome} inválida: {e.get('carga_kg')!r}")
        out.append({**e, "ordem": e.get("ordem") or i, "series": int(n), "carga_kg": kg})
    data["exercicios"] = out
    if "id" not in data:  # a new ficha: its creation time orders it in the rotation
        data.setdefault("criado_em", dates.now_iso())
    return data


def _so_escalares(rt: RecordType, data: dict):
    """A list or object is only accepted in a JSON field or as the child rows; checked before anything reads the
    input (the duplicate check and the normalizers query with these values)."""
    for k, v in data.items():
        if isinstance(v, (list, dict)) and k not in rt.json_fields and not (rt.child and k == rt.child[0]):
            raise ValidationError(f"{k} deve ser um valor simples, não uma lista ou objeto")


def add(conn, tipo: str, data: dict) -> int:
    rt = _rtype(tipo)
    _so_escalares(rt, data)
    if tipo == "serie" and data.get("cliente_id"):  # a retried write returns the set already stored
        dup = conn.execute("SELECT id FROM series WHERE cliente_id=?", (data["cliente_id"],)).fetchone()
        if dup:
            return dup["id"]
    norm = _normalizer(tipo)
    if norm:
        data = norm(conn, dict(data))
    row, children = _prepare(conn, rt, data, partial=False)
    for k, v in rt.defaults.items():
        row.setdefault(k, v)
    if tipo in ("refeicao", "estoque"):
        row.setdefault("criado_em", dates.now_iso())
    if tipo == "nota":
        row.setdefault("data", dates.today())
    if tipo == "rotina":  # a routine never applies to days before it existed
        row.setdefault("inicio", dates.today())
    cols = ", ".join(row)
    try:
        cur = conn.execute(f"INSERT INTO {rt.table} ({cols}) VALUES ({', '.join('?' * len(row))})",
                           tuple(row.values()))
    except sqlite3.IntegrityError as e:
        if tipo == "serie" and row.get("cliente_id"):  # a concurrent retry stored it between check and insert
            dup = conn.execute("SELECT id FROM series WHERE cliente_id=?", (row["cliente_id"],)).fetchone()
            if dup:
                return dup["id"]
        raise ValidationError(f"registro inválido ou duplicado em {tipo}: {e}") from None
    pid = row[rt.key] if rt.key != "id" else cur.lastrowid
    if children:
        _insert_children(conn, rt, cur.lastrowid, children)
    return pid


def _get(conn, rt: RecordType, key):
    return conn.execute(f"SELECT * FROM {rt.table} WHERE {rt.key}=?", (key,)).fetchone()


def edit(conn, tipo: str, id, patch: dict) -> None:
    rt = _rtype(tipo)
    _so_escalares(rt, patch)
    current = _get(conn, rt, id)
    if current is None:
        raise ValidationError(f"{tipo} {id} não existe")
    norm = _normalizer(tipo)
    if tipo == "ficha" and "exercicios" in patch:
        patch = _normalize_ficha(conn, {"id": id, **patch})
        patch.pop("id")
    if tipo == "estoque" and "embalagens" in patch:
        patch = norm(conn, {"produto_id": current["produto_id"], **patch})
    if norm and "kcal_rotulo" in patch:
        merged = {k: current[k] for k in ("prot_g", "carb_g", "gord_g", "fibra_g", "nota") if current[k] is not None}
        merged.update(patch)
        fixed = norm(conn, merged)
        patch = {**{k: v for k, v in patch.items() if k in rt.fields + PROV}, "kcal": fixed["kcal"]}
        if fixed.get("nota") is not None:
            patch["nota"] = fixed["nota"]
    if (tipo == "refeicao" and {"porcoes", "produto_id"} & set(patch)
            and not set(patch) & {"kcal", "prot_g", "carb_g", "gord_g", "kcal_rotulo"}):
        pid = patch.get("produto_id", current["produto_id"])
        if pid:  # rescale from the product
            fixed = norm(conn, {"produto_id": pid, "porcoes": patch.get("porcoes", current["porcoes"])})
            patch = {**patch, **{k: fixed[k] for k in ("kcal", "prot_g", "carb_g", "gord_g", "fibra_g", "sodio_mg")
                                 if k in fixed}}
    row, children = _prepare(conn, rt, patch, partial=True)
    if row:
        sets = ", ".join(f"{k}=?" for k in row)
        try:
            conn.execute(f"UPDATE {rt.table} SET {sets} WHERE {rt.key}=?", (*row.values(), id))
        except sqlite3.IntegrityError as e:
            raise ValidationError(f"edição inválida em {tipo}: {e}") from None
    if children is not None:
        ch = rt.child[1]
        conn.execute(f"DELETE FROM {ch.table} WHERE {ch.fk}=?", (id,))
        _insert_children(conn, rt, id, children)


def remove(conn, tipo: str, id) -> None:
    rt = _rtype(tipo)
    row = _get(conn, rt, id)
    if row is None:
        raise ValidationError(f"{tipo} {id} não existe")
    if tipo == "refeicao" and row["origem"] == "rotina":  # otherwise the routine would put it straight back
        conn.execute("INSERT OR IGNORE INTO rotina_pulos (data, rotina_id) VALUES (?,?)", (row["data"], row["rotina_id"]))
    try:
        conn.execute(f"DELETE FROM {rt.table} WHERE {rt.key}=?", (id,))
    except sqlite3.IntegrityError:
        hint = " Para tirar da rotina, use: edit rotina <id> '{\"ativo\":0}'." if tipo in ("rotina", "produto") else ""
        raise ValidationError(f"{tipo} {id} está em uso por outros registros e não pode ser apagado.{hint}") from None


def list_records(conn, tipo: str, data: str | None = None) -> list[dict]:
    rt = _rtype(tipo)
    date_col = "data" if "data" in rt.fields else None
    sql, args = f"SELECT * FROM {rt.table}", ()
    if data and date_col:
        sql, args = sql + " WHERE data=?", (data,)
    order = "data, " if date_col else ""
    rows = [dict(r) for r in conn.execute(sql + f" ORDER BY {order}{rt.key}", args)]
    for r in rows:
        for k in rt.json_fields:
            if r.get(k):
                r[k] = json.loads(r[k])
    if rt.child:
        ch = rt.child[1]
        for r in rows:
            r[rt.child[0]] = [dict(c) for c in conn.execute(f"SELECT * FROM {ch.table} WHERE {ch.fk}=?", (r["id"],))]
    return rows
