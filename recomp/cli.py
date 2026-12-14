"""python -m recomp — the only way records are written."""
import argparse
import json
import sys

from recomp import attachments, db, records
from recomp.records import ValidationError


def _json_arg(s: str) -> dict:
    try:
        return json.loads(s)
    except json.JSONDecodeError as e:
        raise ValidationError(f"JSON inválido: {e}") from None


def _key(tipo: str, raw: str):
    return int(raw) if records.RECORD_TYPES[tipo].key == "id" else raw


def _date_of(conn, tipo, key):
    rt = records.RECORD_TYPES[tipo]
    if "data" not in rt.fields:
        return None
    row = conn.execute(f"SELECT data FROM {rt.table} WHERE {rt.key}=?", (key,)).fetchone()
    return row["data"] if row else None


def _with_resumo(conn, result, data):
    from recomp.summary import resumo
    if data:
        result["resumo"] = resumo(conn, data)
    return result


def cmd_add(conn, a):
    key = records.add(conn, a.tipo, _json_arg(a.json))
    return _with_resumo(conn, {"id": key}, _date_of(conn, a.tipo, key))


def cmd_edit(conn, a):
    key = _key(a.tipo, a.id)
    records.edit(conn, a.tipo, key, _json_arg(a.json))
    return _with_resumo(conn, {"ok": True}, _date_of(conn, a.tipo, key))


def cmd_rm(conn, a):
    key = _key(a.tipo, a.id)
    data = _date_of(conn, a.tipo, key)
    records.remove(conn, a.tipo, key)
    return _with_resumo(conn, {"ok": True}, data)


def cmd_resumo(conn, a):
    from recomp import dates
    from recomp.summary import resumo
    return resumo(conn, a.data or dates.today())


def cmd_list(conn, a):
    return records.list_records(conn, a.tipo, a.data)


def _resolve(dados: dict, refs: dict) -> dict:
    out = {}
    for k, v in dados.items():
        if isinstance(v, str) and v.startswith("@"):
            if v[1:] not in refs:
                raise ValidationError(f"referência desconhecida: {v}")
            v = refs[v[1:]]
        out[k] = v
    return out


def cmd_importar(conn, a):
    """File: [{"tipo", "dados", "ref"?}]. "@ref" values resolve to earlier ids; tipo "pular_rotina" skips a routine item."""
    from recomp import routine
    with open(a.arquivo) as f:
        items = json.load(f)
    ids, refs = [], {}
    for n, it in enumerate(items, 1):
        try:
            dados = _resolve(it["dados"], refs)
            if it["tipo"] == "pular_rotina":
                routine.skip(conn, dados["data"], dados["rotina_id"])
                continue
            key = records.add(conn, it["tipo"], dados)
        except (ValidationError, KeyError) as e:
            raise ValidationError(f"item {n}: {e}") from None
        ids.append(key)
        if "ref" in it:
            refs[it["ref"]] = key
    return {"importados": len(ids), "ids": ids}


def cmd_anexo(conn, a):
    return {"id": attachments.store(conn, a.caminho, a.tipo)}


def cmd_rotina(conn, a):
    from recomp import dates, routine
    data = a.data or dates.today()
    if a.acao == "aplicar":
        return {"novos": routine.ensure_routine(conn, data)}
    if a.rotina_id is None:
        raise ValidationError("informe o id da rotina")
    (routine.skip if a.acao == "pular" else routine.unskip)(conn, data, a.rotina_id)
    return {"ok": True}


def cmd_meta(conn, a):
    from recomp import dates, targets
    hoje = dates.today()
    if a.acao == "avaliar":
        return {"proposta": targets.evaluate(conn, hoje), "pendente": targets.pending(conn)}
    if a.id is None:
        raise ValidationError("informe o id da proposta")
    targets.decide(conn, a.id, a.acao == "aceitar", hoje)
    return {"meta_vigente": targets.target_for(conn, hoje)}


def cmd_apple_health(conn, a):
    from recomp import apple_health
    return {"importados": apple_health.importar(conn, a.caminho)}


def cmd_projecao(conn, a):
    from recomp import dates, projecao
    r = projecao.estimar(conn, a.data or dates.today())
    if r is None:
        raise ValidationError("sem avaliação corporal: a projeção começa na primeira avaliação")
    return {k: v for k, v in r.items() if k != "serie"} if not a.serie else r


def cmd_progressao(conn, a):
    from recomp import dates, progressao
    return progressao.recomendar(conn, a.data or dates.today())


def cmd_estoque(conn, a):
    from recomp import dates, estoque
    return estoque.situacao(conn, a.data or dates.today())


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m recomp")
    sub = p.add_subparsers(dest="cmd", required=True)
    tipos = list(records.RECORD_TYPES)

    s = sub.add_parser("add"); s.add_argument("tipo", choices=tipos); s.add_argument("json")
    s.set_defaults(fn=cmd_add)
    s = sub.add_parser("edit"); s.add_argument("tipo", choices=tipos); s.add_argument("id"); s.add_argument("json")
    s.set_defaults(fn=cmd_edit)
    s = sub.add_parser("rm"); s.add_argument("tipo", choices=tipos); s.add_argument("id")
    s.set_defaults(fn=cmd_rm)
    s = sub.add_parser("list"); s.add_argument("tipo", choices=tipos); s.add_argument("--data")
    s.set_defaults(fn=cmd_list)
    s = sub.add_parser("importar"); s.add_argument("arquivo")
    s.set_defaults(fn=cmd_importar)
    s = sub.add_parser("anexo"); s.add_argument("caminho"); s.add_argument("--tipo", required=True)
    s.set_defaults(fn=cmd_anexo)
    s = sub.add_parser("rotina"); s.add_argument("acao", choices=["aplicar", "pular", "desfazer-pulo"])
    s.add_argument("data", nargs="?"); s.add_argument("rotina_id", nargs="?", type=int)
    s.set_defaults(fn=cmd_rotina)
    s = sub.add_parser("meta"); s.add_argument("acao", choices=["avaliar", "aceitar", "recusar"])
    s.add_argument("id", nargs="?", type=int)
    s.set_defaults(fn=cmd_meta)
    s = sub.add_parser("projecao"); s.add_argument("--data"); s.add_argument("--serie", action="store_true")
    s.set_defaults(fn=cmd_projecao)
    s = sub.add_parser("progressao"); s.add_argument("--data")
    s.set_defaults(fn=cmd_progressao)
    s = sub.add_parser("estoque"); s.add_argument("--data")
    s.set_defaults(fn=cmd_estoque)
    s = sub.add_parser("resumo"); s.add_argument("--data")
    s.set_defaults(fn=cmd_resumo)
    s = sub.add_parser("apple-health"); s.add_argument("caminho", help="exportar.xml / export.xml da exportação")
    s.set_defaults(fn=cmd_apple_health)
    s = sub.add_parser("serve"); s.add_argument("--porta", type=int, default=8765)
    s.add_argument("--porta-tailnet", type=int, default=8766)
    s.set_defaults(fn=None)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "serve":
        from recomp.server import serve
        serve(args.porta, porta_tailnet=args.porta_tailnet)
        return 0
    conn = db.connect()
    try:
        with conn:  # one transaction per command: all or nothing
            result = args.fn(conn, args)
    except ValidationError as e:
        print(json.dumps({"erro": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 2
    finally:
        conn.close()
    print(json.dumps(result, ensure_ascii=False, indent=1, default=str))
    return 0
