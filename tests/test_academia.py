import unittest

from recomp import academia, progressao
from recomp.records import ValidationError, add, edit, list_records, remove
from tests.helpers import temp_conn
from tests.test_training import add_quadriceps

LP, HACK, EXT = "Leg press 45°", "Hack linear", "Cadeira extensora"


def serie(conn, data, nome, ex, reps, carga, **kw):
    return add(conn, "serie", {"data": data, "nome": nome, "exercicio": ex, "reps": reps, "carga_kg": carga, **kw})


class AcademiaTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        for ex, g in [(LP, "Quadríceps"), (HACK, "Quadríceps"), (EXT, "Quadríceps"), ("Remada", "Costas")]:
            add(self.conn, "exercicio", {"nome": ex, "grupo": g})
        add_quadriceps(self.conn, "2026-11-07")
        add(self.conn, "treino", {"data": "2026-11-08", "nome": "Costas", "fonte": "app_academia", "confianca": "alta",
                                  "series": [{"exercicio": "Remada", "ordem": 1, "reps": 12, "carga_kg": 30}]})

    def nomes(self, plano):
        return [e["exercicio"] for e in plano["exercicios"]]

    def test_plan_from_last_session_of_workout(self):
        p = academia.plano_hoje(self.conn, "2026-11-09")
        self.assertEqual((p["treino"], p["treinos"], p["treino_id"]), ("Quadríceps", ["Quadríceps", "Costas"], None))
        self.assertEqual(p["data"], "2026-11-09")
        self.assertEqual(academia.plano_hoje(temp_conn(), "2026-11-09")["data"], "2026-11-09")  # no workout yet
        self.assertEqual(p["ultima"], "2026-11-07")
        self.assertIsNone(academia.plano_hoje(temp_conn(), "2026-11-09")["ultima"])
        self.assertEqual(self.nomes(p), [EXT, "Cadeira adutora", "Agachamento hack", LP,
                                         "Panturrilha sentada", "Extensora unilateral"])
        lp = p["exercicios"][3]
        self.assertEqual((lp["ordem"], lp["series_previstas"], lp["grupo"], lp["feitas"], lp["sugestao"]),
                         (4, 3, "Quadríceps", [], None))
        rec = next(e for e in progressao.recomendar(self.conn, "2026-11-09")["exercicios"] if e["exercicio"] == LP)
        self.assertEqual(lp["carga"], rec["proxima"]["carga"])
        self.assertEqual(lp["reps_alvo"], rec["proxima"]["reps_alvo"])
        self.assertEqual(lp["piso"], max(progressao.MIN_REPS, lp["reps_alvo"] - progressao.FAIXA_REPS))
        self.assertEqual(sorted(lp["tabela"], key=int), [str(r) for r in range(1, 31)])
        self.assertEqual(academia.plano_hoje(self.conn, "2026-11-09", "Costas")["treino"], "Costas")

    def test_offline_tables_come_from_the_rule(self):
        lp = next(e for e in academia.plano_hoje(self.conn, "2026-11-09")["exercicios"] if e["exercicio"] == LP)
        presc = {"reps_alvo": lp["reps_alvo"], "passo_kg": lp["passo_kg"], "e1rm": None}
        rec = next(e for e in progressao.recomendar(self.conn, "2026-11-09")["exercicios"] if e["exercicio"] == LP)
        presc["e1rm"] = next((p for p in rec["prescricoes"] if p["treino"] == "Quadríceps"), rec).get("e1rm") or rec.get("e1rm")
        abaixo = str(lp["piso"] - 1)
        for chave, ultima in (("tabela", False), ("tabela_ultima", True)):
            self.assertEqual(sorted(lp[chave], key=int), [str(r) for r in range(1, 31)])
            for r, v in lp[chave].items():
                self.assertEqual(v, progressao.sugerir_serie(presc, lp["carga"], int(r), True, ultima))
        # below the floor: a middle set drops a step, the last one keeps the load (fatigue)
        self.assertEqual(lp["tabela"][abaixo]["acao"], "reduzir")
        self.assertEqual(lp["tabela_ultima"][abaixo]["acao"], "manter")
        self.assertEqual(lp["sem_falha"], progressao.sugerir_serie(presc, lp["carga"], 1, False, False))
        self.assertEqual(lp["sem_falha"]["carga"], lp["carga"])

    def test_substitute_does_not_change_next_plan(self):
        serie(self.conn, "2026-11-14", "Quadríceps", HACK, 10, 100, substitui=LP)
        hoje = academia.plano_hoje(self.conn, "2026-11-14")
        self.assertEqual(hoje["treino"], "Quadríceps")
        hack = next(e for e in hoje["exercicios"] if e["exercicio"] == HACK)
        self.assertEqual((hack["substitui"], len(hack["feitas"])), (LP, 1))
        self.assertNotIn(LP, self.nomes(hoje))
        prox = academia.plano_hoje(self.conn, "2026-11-15", "Quadríceps")
        self.assertIn(LP, self.nomes(prox))
        self.assertNotIn(HACK, self.nomes(prox))
        self.assertIsNone(next(e for e in prox["exercicios"] if e["exercicio"] == LP)["substitui"])

    def test_skipped_exercise_comes_back(self):
        serie(self.conn, "2026-11-14", "Quadríceps", EXT, 10, 61)
        tid = self.conn.execute("SELECT id FROM treinos WHERE data='2026-11-14'").fetchone()["id"]
        academia.pular(self.conn, "2026-11-14", "Quadríceps", LP)
        academia.pular(self.conn, "2026-11-14", "Quadríceps", LP)  # idempotent
        self.assertEqual(len(list_records(self.conn, "pulo")), 1)
        self.assertNotIn(LP, self.nomes(academia.plano_hoje(self.conn, "2026-11-14")))
        prox = academia.plano_hoje(self.conn, "2026-11-15", "Quadríceps")
        lp = next(e for e in prox["exercicios"] if e["exercicio"] == LP)
        self.assertEqual(lp["series_previstas"], 3)
        self.assertEqual(self.nomes(prox), [EXT, LP])
        self.assertEqual(academia.plano_hoje(self.conn, "2026-11-14")["treino_id"], tid)

    def test_pular_creates_todays_workout(self):
        academia.pular(self.conn, "2026-11-14", "Quadríceps", LP)
        self.assertEqual(len(list_records(self.conn, "treino", "2026-11-14")), 1)

    def test_done_sets_fill_feitas_and_suggestion(self):
        sid = serie(self.conn, "2026-11-14", "Quadríceps", LP, 10, 65)
        p = academia.plano_hoje(self.conn, "2026-11-14")
        lp = next(e for e in p["exercicios"] if e["exercicio"] == LP)
        self.assertEqual([(f["id"], f["carga_kg"], f["reps"], f["falha"]) for f in lp["feitas"]],
                         [(sid, 65, 10, True)])
        self.assertEqual(lp["sugestao"]["acao"], "manter")
        edit(self.conn, "serie", sid, {"reps": 4})
        lp = next(e for e in academia.plano_hoje(self.conn, "2026-11-14")["exercicios"] if e["exercicio"] == LP)
        self.assertEqual(lp["sugestao"]["acao"], "reduzir")
        remove(self.conn, "serie", sid)
        lp = next(e for e in academia.plano_hoje(self.conn, "2026-11-14")["exercicios"] if e["exercicio"] == LP)
        self.assertEqual((lp["feitas"], lp["sugestao"]), ([], None))

    def test_plan_stable_while_logging(self):
        antes = next(e for e in academia.plano_hoje(self.conn, "2026-11-14")["exercicios"] if e["exercicio"] == LP)
        serie(self.conn, "2026-11-14", "Quadríceps", LP, 20, 65)
        depois = next(e for e in academia.plano_hoje(self.conn, "2026-11-14")["exercicios"] if e["exercicio"] == LP)
        self.assertEqual((antes["carga"], antes["reps_alvo"]), (depois["carga"], depois["reps_alvo"]))

    def test_frozen_plan_keeps_todays_sleep(self):
        """After the first set the plan still reads today's sleep: it holds the increase like the summary does."""
        add(self.conn, "exercicio", {"nome": "Rosca", "grupo": "Bíceps", "passo_kg": 2})
        add(self.conn, "treino", {"data": "2026-11-20", "nome": "Braço", "fonte": "app_academia", "confianca": "alta",
                                  "series": [{"exercicio": "Rosca", "ordem": i, "reps": 15, "carga_kg": 40}
                                             for i in (1, 2, 3)]})
        add(self.conn, "meta", {"vigente_desde": "2026-11-01", "kcal_min": 2200, "prot_min": 165, "sono_h": 7})
        add(self.conn, "sono", {"data": "2026-11-22", "minutos": 240, "fonte": "apple_health", "confianca": "alta"})
        rosca = lambda p: next(e for e in p["exercicios"] if e["exercicio"] == "Rosca")
        resumo = next(e for e in progressao.recomendar(self.conn, "2026-11-22", ["Rosca"])["exercicios"])["proxima"]
        antes = rosca(academia.plano_hoje(self.conn, "2026-11-22", "Braço"))
        serie(self.conn, "2026-11-22", "Braço", "Rosca", 15, 40)
        depois = rosca(academia.plano_hoje(self.conn, "2026-11-22", "Braço"))
        self.assertEqual((resumo["acao"], resumo["carga"]), ("manter", 40))
        self.assertEqual((antes["carga"], depois["carga"]), (40, 40))
        self.assertIn("sono", depois["motivo"])

    def test_calibration_stable_across_first_set(self):
        hoje = "2026-11-29"  # 22 days after the last Quadríceps session
        lp = lambda: next(e for e in academia.plano_hoje(self.conn, hoje, "Quadríceps")["exercicios"]
                          if e["exercicio"] == LP)
        antes = lp()
        serie(self.conn, hoje, "Quadríceps", LP, 12, 65)
        depois = lp()
        self.assertTrue(antes["calibracao"])
        self.assertEqual((depois["calibracao"], depois["carga"]), (True, antes["carga"]))

    def test_historico_and_alternativas_per_workout(self):
        """A machine trained 3×20 in one workout and 3×12 in another: the next load follows the workout asked."""
        PS, PE = "Panturrilha sentada", "Panturrilha em pé"
        for ex in (PS, PE):
            add(self.conn, "exercicio", {"nome": ex, "grupo": "Panturrilha"})
        add(self.conn, "treino", {"data": "2026-11-08", "nome": "Glúteo", "fonte": "app_academia", "confianca": "alta",
                                  "series": [{"exercicio": PS, "ordem": i, "reps": 12, "carga_kg": 100}
                                             for i in (1, 2, 3)]})
        hoje = "2026-11-10"
        q = academia.historico(self.conn, PS, hoje, "Quadríceps")["proxima"]
        g = academia.historico(self.conn, PS, hoje, "Glúteo")["proxima"]
        self.assertEqual((q["reps_alvo"], g["reps_alvo"]), (20, 12))
        self.assertLess(q["carga"], g["carga"])
        plano = {e["exercicio"]: e for e in academia.plano_hoje(self.conn, hoje, "Quadríceps")["exercicios"]}
        self.assertEqual(q["carga"], plano[PS]["carga"])
        alt = {a["exercicio"]: a for a in academia.alternativas(self.conn, hoje, PE, "Quadríceps")}
        self.assertEqual((alt[PS]["carga"], alt[PS]["reps_alvo"]), (q["carga"], 20))
        alt = {a["exercicio"]: a for a in academia.alternativas(self.conn, hoje, PE, "Glúteo")}
        self.assertEqual((alt[PS]["carga"], alt[PS]["reps_alvo"]), (g["carga"], 12))

    def test_calibration_flag_flows_to_plan(self):
        p = academia.plano_hoje(self.conn, "2026-12-13", "Quadríceps")
        lp = next(e for e in p["exercicios"] if e["exercicio"] == LP)
        self.assertTrue(lp["calibracao"])
        self.assertIn("recalibrar", lp["motivo"])

    def test_trocar_and_alternativas(self):
        serie(self.conn, "2026-11-01", "Quadríceps", HACK, 10, 100)
        n = len(list_records(self.conn, "serie"))
        ex = academia.trocar(self.conn, "2026-11-09", "Quadríceps", LP, HACK)
        self.assertEqual((ex["exercicio"], ex["substitui"], ex["series_previstas"], ex["feitas"]), (HACK, LP, 3, []))
        self.assertEqual(len(list_records(self.conn, "serie")), n)
        alt = academia.alternativas(self.conn, "2026-11-09", LP)
        self.assertIn(HACK, [a["exercicio"] for a in alt])
        self.assertNotIn(LP, [a["exercicio"] for a in alt])
        self.assertNotIn("Remada", [a["exercicio"] for a in alt])

    def test_historico_includes_anexo_ids(self):
        tid = self.conn.execute("SELECT id FROM treinos WHERE data='2026-11-07'").fetchone()["id"]
        cols = [r[1] for r in self.conn.execute("PRAGMA table_info(anexos)")]
        vals = {c: "x" for c in cols if c != "id"}
        self.conn.execute(f"INSERT INTO anexos (id, {', '.join(vals)}) VALUES (7, {', '.join('?' * len(vals))})",
                          tuple(vals.values()))
        self.conn.execute("UPDATE treinos SET anexo_id=7 WHERE id=?", (tid,))
        serie(self.conn, "2026-11-14", "Quadríceps", LP, 12, 65)
        add(self.conn, "tecnica", {"exercicio": LP, "padrao": "empurrar_pernas", "passos": ["a", "b"],
                                   "musculos": {"principal": ["Quadríceps"]},
                                   "posicoes": [{"nome": "Meio", "pes": [[105, 130], [195, 130]]}]})
        add(self.conn, "nota", {"exercicio": LP, "texto": "hack 27,3 kg", "data": "2026-11-01"})
        add(self.conn, "nota", {"exercicio": LP, "texto": "pés altos", "data": "2026-11-05"})
        h = academia.historico(self.conn, LP, "2026-11-14")
        self.assertEqual([(s["data"], s["anexo_id"], len(s["series"])) for s in h["sessoes"]],
                         [("2026-11-14", None, 1), ("2026-11-07", 7, 3)])
        self.assertEqual(h["tecnica"]["passos"], ["a", "b"])
        self.assertEqual(h["tecnica"]["musculos"], {"principal": ["Quadríceps"]})  # JSON fields come decoded
        self.assertEqual(h["tecnica"]["posicoes"][0]["pes"], [[105, 130], [195, 130]])
        self.assertEqual([n["texto"] for n in h["notas"]], ["pés altos", "hack 27,3 kg"])  # newest first
        for k in ("proxima", "e1rm", "e1rm_sd", "tendencia_pct_sem", "recorde_carga", "passo_kg"):
            self.assertIn(k, h)
        self.assertEqual(h["recorde_carga"]["carga"], 65)
        self.assertIsNone(academia.historico(self.conn, "Remada", "2026-11-14")["tecnica"])

    def test_maquinas_in_group_order(self):
        m = academia.maquinas(self.conn)
        self.assertEqual([g["grupo"] for g in m], ["Costas", "Quadríceps"])
        self.assertEqual(m[1]["exercicios"], sorted([LP, HACK, EXT]))

    def test_fim_treino_volume(self):
        add(self.conn, "treino", {"data": "2026-11-09", "nome": "Quadríceps", "inicio": "07:00", "duracao_min": 60,
                                  "fonte": "informado", "confianca": "alta"})
        tid = self.conn.execute("SELECT id FROM treinos WHERE data='2026-11-09'").fetchone()["id"]
        add(self.conn, "serie", {"treino_id": tid, "exercicio": LP, "reps": 10, "carga_kg": 70})
        add(self.conn, "serie", {"treino_id": tid, "exercicio": LP, "reps": 10, "carga_kg": 70})
        add(self.conn, "serie", {"treino_id": tid, "exercicio": "Extensora unilateral",
                                 "reps_texto": "5*5*5*5", "carga_kg": 20})
        add(self.conn, "serie", {"treino_id": tid, "exercicio": EXT, "reps": 10, "carga_kg": 61})
        f = academia.fim_treino(self.conn, tid, "2026-11-09")
        self.assertEqual((f["series"], f["volume_kg"], f["inicio"], f["fim"]), (4, 1400 + 400 + 610, "07:00", "08:00"))
        self.assertEqual([(r["exercicio"], r["tipo"]) for r in f["recordes"] if r["tipo"] == "carga"],
                         [(LP, "carga")])  # 70 > 65; Extensora 61 is not above 61
        self.assertEqual({p["exercicio"] for p in f["proximas"]}, {LP, "Extensora unilateral", EXT})
        self.assertTrue(all({"exercicio", "carga", "acao"} <= set(p) for p in f["proximas"]))
        self.assertIn("Quadríceps", [v["grupo"] for v in f["volume_semana"]])
        self.assertNotIn("Costas", [v["grupo"] for v in f["volume_semana"]])

    def test_recordes_sessao_carga_e_reps(self):
        antes = [{"carga_kg": 60, "reps": 10}, {"carga_kg": 65, "reps": 8}]
        self.assertEqual(academia.recordes_sessao(antes, [{"carga_kg": 65, "reps": 10}], "X"),
                         [{"exercicio": "X", "tipo": "reps", "carga_kg": 65, "reps": 10, "anterior_reps": 8}])
        self.assertEqual(academia.recordes_sessao(antes, [{"carga_kg": 70, "reps": 6}], "X"),
                         [{"exercicio": "X", "tipo": "carga", "carga_kg": 70, "anterior_kg": 65}])
        self.assertEqual(academia.recordes_sessao([], [{"carga_kg": 70, "reps": 6}], "X"), [])
        self.assertEqual(academia.recordes_sessao(antes, [{"carga_kg": 65, "reps": None, "reps_texto": "5*5"}], "X"), [])
        self.assertEqual(academia.recordes_sessao(antes, [{"carga_kg": 62.5, "reps": 20}], "X"), [])  # load never used

    def test_fim_treino_progresso(self):
        add(self.conn, "treino", {"data": "2026-11-09", "nome": "Quadríceps", "fonte": "informado", "confianca": "alta"})
        tid = self.conn.execute("SELECT id FROM treinos WHERE data='2026-11-09'").fetchone()["id"]
        add(self.conn, "serie", {"treino_id": tid, "exercicio": LP, "reps": 10, "carga_kg": 70})   # up from 65
        add(self.conn, "serie", {"treino_id": tid, "exercicio": EXT, "reps": 1, "carga_kg": 10})   # down
        add(self.conn, "serie", {"treino_id": tid, "exercicio": "Remada", "reps": 12, "carga_kg": 30})  # same
        self.assertEqual(academia.fim_treino(self.conn, tid, "2026-11-09")["progresso"], {"n": 1, "de": 3})

    def avaliacao(self, data, peso, gord_pct, muscular):
        add(self.conn, "avaliacao", {"data": data, "peso_kg": peso, "gord_pct": gord_pct, "muscular_kg": muscular,
                                     "gord_kg": round(peso * gord_pct / 100, 2),
                                     "fonte": "avaliacao", "confianca": "alta"})

    def test_progresso_corpo(self):
        self.assertIsNone(academia.progresso(self.conn, "2026-11-09")["corpo"])
        self.avaliacao("2026-05-13", 90.0, 25.0, 33.0)
        self.assertIsNone(academia.progresso(self.conn, "2026-11-09")["corpo"])  # one assessment: nothing to compare
        self.avaliacao("2026-10-27", 82.0, 19.0, 34.0)
        p = academia.progresso(self.conn, "2026-11-09")
        self.assertEqual((p["corpo"]["de"]["data"], p["corpo"]["ate"]["data"]), ("2026-05-13", "2026-10-27"))
        self.assertAlmostEqual(p["corpo"]["de"]["gord_kg"], 22.5, places=1)
        self.assertEqual(p["corpo"]["ate"]["muscular_kg"], 34.0)
        self.assertEqual([a["data"] for a in p["avaliacoes"]], ["2026-05-13", "2026-10-27"])
        self.assertEqual(set(p["estimativa"]), {"data", "bf_pct", "bf_sd", "preliminar"})

    def test_progresso_recordes_30_dias(self):
        serie(self.conn, "2026-09-25", "Costas", "Remada", 12, 20)
        serie(self.conn, "2026-09-30", "Costas", "Remada", 12, 25)   # load record, 40 days before
        serie(self.conn, "2026-11-04", "Costas", "Remada", 10, 28)   # load record, 5 days before
        r = academia.progresso(self.conn, "2026-11-09")["recordes"]
        self.assertEqual([(x["exercicio"], x["data"], x["tipo"], x["carga_kg"]) for x in r if x["exercicio"] == "Remada"],
                         [("Remada", "2026-11-08", "carga", 30), ("Remada", "2026-11-04", "carga", 28)])  # newest first

    def test_progresso_semana_e_forca(self):
        for d, kg in (("2026-10-12", 100), ("2026-10-19", 110), ("2026-10-26", 120), ("2026-11-02", 130)):
            serie(self.conn, d, "Costas", "Supino", 10, kg)
        p = academia.progresso(self.conn, "2026-11-09")
        self.assertGreaterEqual(p["forca"]["subindo"], 1)
        self.assertGreaterEqual(p["forca"]["total"], p["forca"]["subindo"])
        self.assertEqual(len(p["semana"]), 2)  # 02–08/11 has workouts
        self.assertTrue({"ini", "treinos", "volume_t"} <= set(p["semana"][0]))
        # nothing logged 16–22/11: no "antes 0", which would read as measured
        self.assertEqual([w["ini"] for w in academia.progresso(self.conn, "2026-11-23")["semana"]], ["2026-11-23"])

    def test_progresso_forca_ignora_exercicio_parado(self):
        # a slope from before 3+ weeks without a record is not strength rising now
        for d, kg in (("2026-09-07", 100), ("2026-09-14", 110), ("2026-09-21", 120), ("2026-09-28", 130)):
            serie(self.conn, d, "Costas", "Supino", 10, kg)
        f = academia.progresso(self.conn, "2026-11-09")["forca"]
        self.assertEqual(f["subindo"], 0)

    def test_treinos_lista(self):
        serie(self.conn, "2026-11-09", "Costas", "Remada", 12, 32)
        t = academia.treinos(self.conn, "2026-11-09")
        self.assertEqual([x["nome"] for x in t], ["Quadríceps", "Costas"])  # rotation: the one done today goes last
        q, c = t
        self.assertEqual((q["ultima"], q["feito_hoje"], q["series"]), ("2026-11-07", False, 20))
        self.assertEqual(q["exercicios"][0], EXT)
        self.assertEqual((c["ultima"], c["feito_hoje"], c["exercicios"]), ("2026-11-08", True, ["Remada"]))

    def test_ficha_define_o_plano(self):
        add(self.conn, "ficha", {"treino": "Quadríceps", "exercicios": [{"exercicio": LP, "series": 4},
                                                                       {"exercicio": EXT, "series": 2}]})
        p = academia.plano_hoje(self.conn, "2026-11-09", "Quadríceps")
        self.assertEqual([(e["exercicio"], e["series_previstas"]) for e in p["exercicios"]], [(LP, 4), (EXT, 2)])
        lp = p["exercicios"][0]
        rec = next(e for e in progressao.recomendar(self.conn, "2026-11-09")["exercicios"] if e["exercicio"] == LP)
        self.assertEqual(lp["carga"], rec["proxima"]["carga"])  # loads still come from history
        self.assertTrue(p["tem_ficha"])
        self.assertFalse(academia.plano_hoje(self.conn, "2026-11-09", "Costas")["tem_ficha"])

    def test_ficha_carga_inicial_sem_historico(self):
        add(self.conn, "exercicio", {"nome": "Supino X", "grupo": "Peito"})
        add(self.conn, "ficha", {"treino": "Peito", "exercicios": [{"exercicio": "Supino X", "carga_kg": 40}]})
        e = academia.plano_hoje(self.conn, "2026-11-09", "Peito")["exercicios"][0]
        self.assertEqual((e["exercicio"], e["carga"], e["series_previstas"]), ("Supino X", 40, 3))

    def test_rotacao_inclui_ficha_sem_sessao(self):
        c = temp_conn()
        add(c, "exercicio", {"nome": "Supino X", "grupo": "Peito"})
        for t in ("A", "B"):
            add(c, "ficha", {"treino": t, "exercicios": [{"exercicio": "Supino X"}]})
        p = academia.plano_hoje(c, "2026-11-09")
        self.assertEqual((p["treinos"], p["treino"]), (["A", "B"], "A"))
        self.assertEqual([x["nome"] for x in academia.treinos(c, "2026-11-09")], ["A", "B"])
        add(self.conn, "exercicio", {"nome": "Supino X", "grupo": "Peito"})
        add(self.conn, "ficha", {"treino": "Z", "exercicios": [{"exercicio": "Supino X"}]})
        self.assertEqual(academia.plano_hoje(self.conn, "2026-11-09")["treinos"][-1], "Z")

    def test_ficha_para_editar_origens(self):
        self.assertEqual(academia.ficha_para_editar(self.conn, "2026-11-09", "Novo"),
                         {"treino": "Novo", "origem": "nova", "exercicios": []})
        f = academia.ficha_para_editar(self.conn, "2026-11-09", "Costas")
        self.assertEqual((f["origem"], [e["exercicio"] for e in f["exercicios"]]), ("sessao", ["Remada"]))
        self.assertEqual((f["exercicios"][0]["grupo"], f["exercicios"][0]["series"], f["exercicios"][0]["carga_kg"]),
                         ("Costas", 1, None))
        academia.salvar_ficha(self.conn, "Costas", [{"exercicio": "Remada", "series": 4}])
        f = academia.ficha_para_editar(self.conn, "2026-11-09", "Costas")
        self.assertEqual((f["origem"], f["exercicios"][0]["series"]), ("ficha", 4))

    def test_salvar_ficha_cria_e_substitui(self):
        academia.salvar_ficha(self.conn, "Costas", [{"exercicio": "Remada", "series": 4}])
        academia.salvar_ficha(self.conn, "Costas", [{"exercicio": LP, "series": 2}, {"exercicio": "Remada"}])
        self.assertEqual(self.conn.execute("SELECT count(*) FROM fichas").fetchone()[0], 1)
        self.assertEqual([(e["exercicio"], e["series"]) for e in academia.ficha(self.conn, "Costas")["exercicios"]],
                         [(LP, 2), ("Remada", 3)])

    def test_salvar_ficha_nova_nao_sobrescreve(self):
        academia.salvar_ficha(self.conn, "A", [{"exercicio": LP}], novo=True)
        for nome in ("A", " a ", "Costas", "costas"):  # an existing ficha or session, any case or spacing
            with self.assertRaises(ValidationError):
                academia.salvar_ficha(self.conn, nome, [{"exercicio": EXT}], novo=True)
        self.assertEqual([e["exercicio"] for e in academia.ficha(self.conn, "A")["exercicios"]], [LP])

    def test_ficha_para_editar_limita_series(self):
        add(self.conn, "treino", {"data": "2026-11-08", "nome": "Abd", "fonte": "informado", "confianca": "alta",
                                  "series": [{"exercicio": "Remada", "reps": 10, "carga_kg": 20}] * 11})
        self.assertEqual(academia.ficha_para_editar(self.conn, "2026-11-09", "Abd")["exercicios"][0]["series"], 10)

    def test_motivo_da_carga_da_ficha(self):
        add(self.conn, "exercicio", {"nome": "Supino X", "grupo": "Peito"})
        add(self.conn, "ficha", {"treino": "Peito", "exercicios": [{"exercicio": "Supino X", "carga_kg": 40}]})
        e = academia.plano_hoje(self.conn, "2026-11-09", "Peito")["exercicios"][0]
        self.assertIn("ficha", e["motivo"])

    def test_rotacao_ficha_de_treino_antigo_vem_primeiro(self):
        add(self.conn, "treino", {"data": "2026-01-05", "nome": "Velho", "fonte": "informado", "confianca": "alta",
                                  "series": [{"exercicio": "Remada", "reps": 10, "carga_kg": 20}]})
        for d in range(10):  # pushes "Velho" out of the last-10-sessions window
            add(self.conn, "treino", {"data": f"2026-10-{10 + d:02d}", "nome": "Costas", "fonte": "informado",
                                      "confianca": "alta", "series": [{"exercicio": "Remada", "reps": 10, "carga_kg": 20}]})
        add(self.conn, "exercicio", {"nome": "Supino X", "grupo": "Peito"})
        add(self.conn, "ficha", {"treino": "Novo", "exercicios": [{"exercicio": "Supino X"}]})
        add(self.conn, "ficha", {"treino": "Velho", "exercicios": [{"exercicio": "Remada"}]})
        r = academia.plano_hoje(self.conn, "2026-11-09")["treinos"]
        self.assertEqual((r[0], r[-1]), ("Velho", "Novo"))  # trained longest ago first; never trained last

    def test_carga_da_ficha_em_historico_e_alternativas(self):
        # one rule everywhere: a ficha's starting load stands for an exercise with no history
        add(self.conn, "exercicio", {"nome": "Leg novo", "grupo": "Quadríceps"})
        add(self.conn, "ficha", {"treino": "Quadríceps", "exercicios": [{"exercicio": LP},
                                                                       {"exercicio": "Leg novo", "carga_kg": 80}]})
        h = academia.historico(self.conn, "Leg novo", "2026-11-09", "Quadríceps")
        self.assertEqual(h["proxima"]["carga"], 80)
        self.assertIn("ficha", h["proxima"]["motivo"])
        alt = {a["exercicio"]: a["carga"] for a in academia.alternativas(self.conn, "2026-11-09", LP, "Quadríceps")}
        self.assertEqual(alt["Leg novo"], 80)
        lp = academia.historico(self.conn, LP, "2026-11-09", "Quadríceps")["proxima"]["carga"]
        self.assertNotEqual(lp, 80)  # history wins over the ficha


if __name__ == "__main__":
    unittest.main()
