import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from recomp import attachments, dates, db
from recomp.records import ValidationError, add, edit, list_records, parse_number, remove
from tests.helpers import temp_conn


class RecordsTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()

    def test_schema_is_idempotent(self):
        path = tempfile.mktemp(suffix=".db")
        db.connect(path).close()
        conn = db.connect(path)
        row = conn.execute("SELECT name FROM sqlite_master WHERE name='refeicoes'").fetchone()
        self.assertIsNotNone(row)

    def test_parse_number_accepts_comma(self):
        self.assertEqual(parse_number("72,5"), 72.5)
        self.assertIsNone(parse_number(""))
        self.assertIsNone(parse_number(None))
        self.assertEqual(parse_number(3), 3.0)

    def test_add_rejects_missing_required(self):
        with self.assertRaises(ValidationError):
            add(self.conn, "peso", {"kg": 80.4, "fonte": "informado", "confianca": "alta"})

    def test_add_rejects_bad_fonte(self):
        with self.assertRaises(ValidationError):
            add(self.conn, "peso", {"data": "2026-10-27", "kg": 80.4, "fonte": "chute", "confianca": "alta"})

    def test_add_rejects_unknown_key(self):
        with self.assertRaises(ValidationError):
            add(self.conn, "peso", {"data": "2026-10-27", "kg": 80.4, "fonte": "informado",
                                    "confianca": "alta", "peso_extra": 1})

    def test_add_parses_comma_numbers(self):
        add(self.conn, "peso", {"data": "2026-10-27", "kg": "80,4", "fonte": "informado", "confianca": "alta"})
        self.assertEqual(list_records(self.conn, "peso")[0]["kg"], 80.4)

    def test_treino_with_series_and_cascade(self):
        tid = add(self.conn, "treino", {
            "data": "2026-10-27", "nome": "Quadríceps", "fonte": "app_academia", "confianca": "alta",
            "series": [
                {"exercicio": "Leg press 45°", "ordem": 1, "reps": 12, "carga_kg": 50},
                {"exercicio": "Leg press 45°", "ordem": 2, "reps": 12, "carga_kg": "65"},
            ],
        })
        self.assertEqual(self.conn.execute("SELECT count(*) FROM series").fetchone()[0], 2)
        remove(self.conn, "treino", tid)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM series").fetchone()[0], 0)

    def test_series_falha_is_a_boolean(self):
        tid = add(self.conn, "treino", {"data": "2026-11-07", "nome": "Q", "fonte": "app_academia",
                                                "confianca": "alta", "series": [
                                                    {"exercicio": "Adutora", "reps": 10, "carga_kg": 117, "falha": False},
                                                    {"exercicio": "Adutora", "reps": 16, "carga_kg": 117}]})
        rows = self.conn.execute("SELECT falha FROM series WHERE treino_id=? ORDER BY id", (tid,)).fetchall()
        self.assertEqual([r[0] for r in rows], [0, 1])
        with self.assertRaises(ValidationError):
            add(self.conn, "treino", {"data": "2026-11-07", "nome": "Q", "fonte": "app_academia",
                                              "confianca": "alta",
                                              "series": [{"exercicio": "Adutora", "reps": 10, "falha": "talvez"}]})

    def test_attachment_dedupes(self):
        src = Path(tempfile.mkdtemp()) / "rotulo.jpg"
        src.write_bytes(b"fake image")
        a = attachments.store(self.conn, str(src), "rotulo")
        b = attachments.store(self.conn, str(src), "rotulo")
        self.assertEqual(a, b)
        path = self.conn.execute("SELECT caminho FROM anexos WHERE id=?", (a,)).fetchone()[0]
        self.assertTrue(os.path.exists(path))
        self.assertEqual(self.conn.execute("SELECT count(*) FROM anexos").fetchone()[0], 1)

    def test_anexo_key_is_stored(self):
        src = Path(tempfile.mkdtemp()) / "print.png"
        src.write_bytes(b"png")
        add(self.conn, "peso", {"data": "2026-10-27", "kg": 80.4, "fonte": "informado",
                                "confianca": "alta", "anexo": str(src)})
        self.assertIsNotNone(list_records(self.conn, "peso")[0]["anexo_id"])

    def test_remove_referenced_product_is_validation_error(self):
        pid = add(self.conn, "produto", {"nome": "Whey", "kcal": 108, "fonte": "rotulo", "confianca": "alta"})
        add(self.conn, "rotina", {"nome": "Shake", "produto_id": pid, "dias": "diario"})
        with self.assertRaises(ValidationError):
            remove(self.conn, "produto", pid)

    def test_today_uses_sao_paulo(self):
        fixed = datetime(2026, 10, 28, 2, 30, tzinfo=timezone.utc)
        with mock.patch("recomp.dates._now_utc", return_value=fixed):
            self.assertEqual(dates.today(), "2026-10-27")


class FichaTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        for n, g in (("Supino", "Peito"), ("Remada", "Costas"), ("Rosca", "Bíceps")):
            add(self.conn, "exercicio", {"nome": n, "grupo": g})

    def test_ficha_add_list_edit_rm(self):
        fid = add(self.conn, "ficha", {"treino": "A", "exercicios": [{"exercicio": "Supino", "series": 4},
                                                                     {"exercicio": "Remada"}]})
        f = list_records(self.conn, "ficha")[0]
        self.assertEqual((f["id"], f["treino"]), (fid, "A"))
        self.assertTrue(f["criado_em"])
        self.assertEqual([(e["ordem"], e["exercicio"], e["series"]) for e in f["exercicios"]],
                         [(1, "Supino", 4), (2, "Remada", 3)])  # order from the list, 3 sets by default
        edit(self.conn, "ficha", fid, {"exercicios": [{"exercicio": "Rosca", "series": 2, "carga_kg": "12,5"}]})
        e = list_records(self.conn, "ficha")[0]["exercicios"]
        self.assertEqual([(x["exercicio"], x["series"], x["carga_kg"]) for x in e], [("Rosca", 2, 12.5)])
        remove(self.conn, "ficha", fid)
        self.assertEqual(list_records(self.conn, "ficha"), [])
        self.assertEqual(self.conn.execute("SELECT count(*) FROM ficha_exercicios").fetchone()[0], 0)

    def test_ficha_rejects_unknown_exercise_and_bad_series(self):
        for exs in ([{"exercicio": "Leg"}], [{"exercicio": "Supino", "series": 0}],
                    [{"exercicio": "Supino", "series": 11}], []):
            with self.assertRaises(ValidationError):
                add(self.conn, "ficha", {"treino": "A", "exercicios": exs})
        with self.assertRaises(ValidationError):
            add(self.conn, "ficha", {"treino": "A"})  # no exercise list at all
        for exs in ([{"exercicio": "Supino", "series": "inf"}], [{"exercicio": "Supino", "series": "nan"}],
                    [{"exercicio": ["Supino"]}], [{"exercicio": "Supino", "carga_kg": -20}],
                    [{"exercicio": "Supino"}, {"exercicio": "Supino"}]):
            with self.assertRaises(ValidationError):  # 400 at the server, never a 500
                add(self.conn, "ficha", {"treino": "A", "exercicios": exs})
        fid = add(self.conn, "ficha", {"treino": "A", "exercicios": [{"exercicio": "Supino"}]})
        with self.assertRaises(ValidationError) as cm:
            edit(self.conn, "ficha", fid, {"exercicios": [{"exercicio": "Leg"}]})
        self.assertIn("não cadastrado", str(cm.exception))


if __name__ == "__main__":
    unittest.main()


class SerieTest(unittest.TestCase):
    def setUp(self):
        self.conn = temp_conn()
        self.s = {"data": "2026-12-13", "nome": "Quadríceps", "exercicio": "Leg press 45°",
                  "ordem": 1, "carga_kg": 160, "reps": 8, "cliente_id": "a1"}

    def test_add_serie_creates_treino_of_the_day(self):
        add(self.conn, "serie", self.s)
        rows = self.conn.execute("SELECT * FROM treinos").fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["data"], rows[0]["nome"]), ("2026-12-13", "Quadríceps"))
        self.assertEqual((rows[0]["fonte"], rows[0]["confianca"]), ("informado", "alta"))
        add(self.conn, "serie", {**self.s, "cliente_id": "a2", "ordem": 2})
        self.assertEqual(self.conn.execute("SELECT count(*) FROM treinos").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT count(DISTINCT treino_id) FROM series").fetchone()[0], 1)

    def test_same_cliente_id_is_idempotent(self):
        a = add(self.conn, "serie", self.s)
        b = add(self.conn, "serie", self.s)
        self.assertEqual(a, b)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM series").fetchone()[0], 1)

    def test_edit_and_remove_single_serie(self):
        a = add(self.conn, "serie", self.s)
        b = add(self.conn, "serie", {**self.s, "cliente_id": "a2"})
        edit(self.conn, "serie", a, {"reps": 7})
        self.assertEqual(self.conn.execute("SELECT reps FROM series WHERE id=?", (a,)).fetchone()[0], 7)
        remove(self.conn, "serie", a)
        self.assertEqual([r["id"] for r in self.conn.execute("SELECT id FROM series")], [b])

    def test_pulo_unique(self):
        tid = add(self.conn, "serie", self.s) and self.conn.execute("SELECT id FROM treinos").fetchone()[0]
        add(self.conn, "pulo", {"treino_id": tid, "exercicio": "Supino"})
        with self.assertRaises(ValidationError):
            add(self.conn, "pulo", {"treino_id": tid, "exercicio": "Supino"})

    def test_tecnica_json_roundtrip(self):
        add(self.conn, "exercicio", {"nome": "Leg press", "grupo": "Quadríceps"})
        passos = [{"texto": "Desça", "etiqueta": "SEGURA", "segundos": 3}]
        add(self.conn, "tecnica", {"exercicio": "Leg press", "padrao": "empurrar_pernas", "passos": passos})
        self.assertEqual(list_records(self.conn, "tecnica")[0]["passos"], passos)
        with self.assertRaises(ValidationError):
            add(self.conn, "tecnica", {"exercicio": "Leg press", "padrao": "voar"})
        with self.assertRaises(ValidationError):  # exercise not in the catalog
            add(self.conn, "tecnica", {"exercicio": "Fantasma", "padrao": "supino"})

    def test_list_or_object_in_a_plain_field_is_rejected(self):
        for campo, v in (("kg", [80]), ("nota", {"a": 1}), ("fonte", ["informado"])):
            with self.assertRaises(ValidationError, msg=campo):
                add(self.conn, "peso", {"data": "2026-12-13", "kg": 80, "fonte": "informado", "confianca": "alta",
                                        campo: v})
        with self.assertRaises(ValidationError):  # child rows too
            add(self.conn, "treino", {"data": "2026-12-13", "nome": "T", "fonte": "informado", "confianca": "alta",
                                      "series": [{"exercicio": "X", "reps": [10]}]})
        self.assertEqual(list_records(self.conn, "peso"), [])

    def test_tecnica_json_fields_validated_on_write(self):
        add(self.conn, "exercicio", {"nome": "Leg press", "grupo": "Quadríceps"})
        musc = {"principal": ["Quadríceps"], "secundarios": ["Glúteos"]}
        add(self.conn, "tecnica", {"exercicio": "Leg press", "padrao": "empurrar_pernas", "musculos": musc,
                                   "erros": '["Travar o joelho"]'})  # JSON text is parsed and stored canonically
        t = list_records(self.conn, "tecnica")[0]
        self.assertEqual(t["musculos"], musc)
        self.assertEqual(t["erros"], ["Travar o joelho"])
        for ruim in ("não é json", "42", '"texto"', 7, True):
            with self.assertRaises(ValidationError, msg=repr(ruim)):
                edit(self.conn, "tecnica", "Leg press", {"passos": ruim})
        with self.assertRaises(ValidationError):
            edit(self.conn, "tecnica", "Leg press", {"musculos": "Quadríceps"})
        self.assertEqual(list_records(self.conn, "tecnica")[0]["musculos"], musc)

    def test_tecnica_cadencia_format(self):
        add(self.conn, "exercicio", {"nome": "Leg press", "grupo": "Quadríceps"})
        add(self.conn, "tecnica", {"exercicio": "Leg press", "padrao": "empurrar_pernas", "cadencia": "3-1-1-0"})
        for ruim in ("3-1-1", "rápido", "3,1,1,0"):
            with self.assertRaises(ValidationError):
                edit(self.conn, "tecnica", "Leg press", {"cadencia": ruim})
        edit(self.conn, "tecnica", "Leg press", {"cadencia": "4-2-1-0"})
        self.assertEqual(list_records(self.conn, "tecnica")[0]["cadencia"], "4-2-1-0")

    def test_nota_defaults_date_and_needs_catalog(self):
        add(self.conn, "exercicio", {"nome": "Leg press", "grupo": "Quadríceps"})
        nid = add(self.conn, "nota", {"exercicio": "Leg press", "texto": "pés mais altos"})
        self.assertEqual(self.conn.execute("SELECT data FROM exercicio_notas WHERE id=?", (nid,)).fetchone()[0],
                         dates.today())
        with self.assertRaises(ValidationError):
            add(self.conn, "nota", {"exercicio": "Fantasma", "texto": "x"})

    def test_migration_adds_columns_to_old_db(self):
        path = tempfile.mktemp(suffix=".db")
        old = sqlite3.connect(path)
        old.executescript("""
            CREATE TABLE treinos (id INTEGER PRIMARY KEY, data TEXT NOT NULL, nome TEXT NOT NULL);
            CREATE TABLE exercicios (nome TEXT PRIMARY KEY, grupo TEXT NOT NULL, passo_kg REAL);
            CREATE TABLE series (id INTEGER PRIMARY KEY, treino_id INTEGER NOT NULL, exercicio TEXT NOT NULL,
              falha INTEGER NOT NULL DEFAULT 1);""")
        old.close()
        conn = db.connect(path)
        cols = lambda t: {r["name"] for r in conn.execute(f"PRAGMA table_info({t})")}
        self.assertLessEqual({"cliente_id", "substitui"}, cols("series"))
        self.assertIn("descanso_s", cols("exercicios"))
        self.assertIsNotNone(conn.execute("SELECT 1 FROM sqlite_master WHERE name='series_cliente'").fetchone())


class SerieRetryTest(unittest.TestCase):
    def test_same_cliente_id_on_two_connections_returns_first_id(self):
        c1 = temp_conn()
        path = c1.execute("PRAGMA database_list").fetchone()["file"]
        c2 = db.connect(path)
        data = {"data": "2026-12-01", "nome": "Costas", "exercicio": "Remada", "reps": 10, "carga_kg": 30,
                "cliente_id": "abc"}
        first = add(c1, "serie", dict(data))
        c1.commit()
        self.assertEqual(add(c2, "serie", dict(data)), first)

    def test_unique_index_race_returns_existing_id(self):
        conn = temp_conn()
        data = {"data": "2026-12-01", "nome": "Costas", "exercicio": "Remada", "reps": 10, "carga_kg": 30,
                "cliente_id": "xyz"}
        first = add(conn, "serie", dict(data))

        class Blind:  # the pre-check sees nothing, as when a concurrent retry commits in between
            def __init__(self, c):
                self.c = c

            def execute(self, sql, *a):
                if sql.startswith("SELECT id FROM series WHERE cliente_id") and not getattr(self, "seen", False):
                    self.seen = True
                    return conn.execute("SELECT id FROM series WHERE 0")
                return self.c.execute(sql, *a)

        self.assertEqual(add(Blind(conn), "serie", dict(data)), first)
