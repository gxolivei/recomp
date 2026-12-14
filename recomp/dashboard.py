"""Everything the dashboard page shows, for one period, as one JSON payload."""
import math

from recomp import acoes, config, dates, estoque, plano, progressao, projecao
from recomp.analytics import verdict, weekly
from recomp.body import avg7, prot_per_kg, sleep_series, weight_series
from recomp.food import day_totals, is_food_day
from recomp.targets import pending, target_for
from recomp.training import exercise_log, volume_by_day

PERIODOS = (7, 30, 90)


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 2) if xs else None


def _tiles(conn, hoje, periodo, proteina, sono):
    ini, prev_ini = dates.shift(hoje, -periodo), dates.shift(hoje, -2 * periodo)
    cur_days = dates.span(ini, dates.shift(hoje, -1))
    prev_days = dates.span(prev_ini, dates.shift(ini, -1))

    def food_mean(days, key):
        return _mean([day_totals(conn, d)[key] for d in days if is_food_day(conn, d)])

    def gkg_mean(days):
        return _mean([prot_per_kg(conn, d) for d in days])

    def sleep_mean(days):
        return _mean([s["horas"] for s in sleep_series(conn, days[0], days[-1])])

    past = [p for p in proteina if p["data"] < hoje]
    return {
        "peso": {"atual": avg7(conn, dates.shift(hoje, -1)), "anterior": avg7(conn, dates.shift(ini, -1)),
                 "serie": [w["media7"] for w in weight_series(conn, ini, dates.shift(hoje, -1))]},
        "proteina": {"atual": gkg_mean(cur_days), "anterior": gkg_mean(prev_days), "serie": [p["prot_g"] for p in past]},
        "calorias": {"atual": food_mean(cur_days, "kcal"), "anterior": food_mean(prev_days, "kcal"),
                     "serie": [p["kcal"] for p in past]},
        "sono": {"atual": sleep_mean(cur_days), "anterior": sleep_mean(prev_days),
                 "serie": [s["horas"] for s in sono if s["data"] < hoje]},
    }


def _events(conn):
    ev = [{"data": r["data"], "label": "Exames"} for r in conn.execute("SELECT DISTINCT data FROM exames")]
    ev += [{"data": r["data"], "label": "Avaliação"} for r in conn.execute("SELECT data FROM avaliacoes")]
    ev += [{"data": r["data"], "label": r["nome"].split()[0]} for r in conn.execute(
        "SELECT d.data, p.nome FROM doses d JOIN protocolo p ON p.id=d.protocolo_id")]
    return sorted(ev, key=lambda e: e["data"])


def _timeline(conn, hoje):
    items = []
    for p in conn.execute("SELECT * FROM protocolo WHERE inicio IS NOT NULL"):
        det = " · ".join(x for x in (p["dose"], p["frequencia"]) if x)
        items.append({"data": p["inicio"], "titulo": f"Início: {p['nome']}", "detalhe": det,
                      "tag": "encerrado" if p["fim"] and p["fim"] < hoje else "atual"})
    for r in conn.execute("SELECT data, count(*) n FROM exames GROUP BY data"):
        items.append({"data": r["data"], "titulo": "Exames", "detalhe": f"{r['n']} resultados registrados", "tag": None})
    for a in conn.execute("SELECT * FROM avaliacoes"):
        det = " · ".join(f"{k} {a[c]:g}".replace(".", ",") for k, c in
                         (("gordura %", "gord_pct"), ("magra kg", "magra_kg"), ("peso kg", "peso_kg")) if a[c] is not None)
        items.append({"data": a["data"], "titulo": "Avaliação corporal", "detalhe": det, "tag": None})
    return sorted(items, key=lambda i: i["data"])


def payload(conn, hoje: str, periodo: int) -> dict:
    if periodo not in PERIODOS:
        raise ValueError(f"periodo deve ser um de {PERIODOS}")
    ini = dates.shift(hoje, -(periodo - 1))
    days = dates.span(ini, hoje)
    t = day_totals(conn, hoje)
    vol = volume_by_day(conn, ini, hoje)
    sono = sleep_series(conn, ini, hoje)
    sono_by = {s["data"]: s["horas"] for s in sleep_series(conn, dates.shift(ini, -1), hoje)}
    proteina = []
    for d in days:
        dt, logged = day_totals(conn, d), is_food_day(conn, d) or d == hoje
        proteina.append({"data": d, "prot_g": dt["prot_g"] if logged else None,
                         "kcal": dt["kcal"] if logged else None, "prot_gkg": prot_per_kg(conn, d)})
    forca = exercise_log(conn, ini, hoje)
    for g in forca:
        for f in g["exercicios"]:
            for s in f["treinos"]:
                s["sono_h"] = sono_by.get(s["data"])
    sono_hoje = conn.execute("SELECT minutos, nota_qualidade FROM sono WHERE data=?", (hoje,)).fetchone()
    return {
        "hoje": {"data": hoje, "totais": {k: v for k, v in t.items() if k != "itens"}, "itens": t["itens"],
                 "meta": target_for(conn, hoje),
                 "fechamento": plano.fechamento(conn, hoje, t, target_for(conn, hoje)),
                 "sono_nota": sono_hoje["nota_qualidade"] if sono_hoje else None,
                 "sono_h": round(sono_hoje["minutos"] / 60, 2) if sono_hoje else None},
        "veredito": verdict(conn, hoje),
        "acoes": acoes.gerar(conn, hoje),
        "tiles": _tiles(conn, hoje, periodo, proteina, sono),
        "peso": weight_series(conn, ini, hoje),
        "dias": [{"data": d, "treinou": d in vol, "volume_kg": vol.get(d, 0)} for d in days],
        "eventos": _events(conn),
        "avaliador": config.carregar()["avaliador"],
        "composicao": [dict(r) for r in conn.execute(
            "SELECT data, peso_kg, gord_pct, gord_kg, magra_kg, muscular_kg FROM avaliacoes ORDER BY data")],
        "forca": forca,
        "proteina": proteina,
        "sono": sono,
        "semanas": weekly(conn, hoje, max(4, math.ceil(periodo / 7))),
        "protocolo": _timeline(conn, hoje),
        "proposta_pendente": pending(conn),
        "projecao": _projection(conn, hoje),
        "progressao": progressao.recomendar(conn, hoje),
        "estoque": estoque.situacao(conn, hoje),
    }


def _projection(conn, hoje):
    r = projecao.estimar(conn, hoje)
    if r is None:
        return None
    ini = dates.shift(hoje, -90)
    r["serie"] = [s for s in r["serie"] if s["data"] >= ini]
    return r
