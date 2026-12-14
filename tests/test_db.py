import os
import sqlite3
import tempfile
import unittest

from recomp import db, records

OLD_PRODUTOS = """CREATE TABLE produtos (
  id INTEGER PRIMARY KEY, nome TEXT UNIQUE NOT NULL, marca TEXT, porcao_desc TEXT,
  kcal REAL, prot_g REAL, carb_g REAL, gord_g REAL, fibra_g REAL, sodio_mg REAL, kcal_rotulo REAL,
  fonte TEXT, confianca TEXT, anexo_id INTEGER, nota TEXT,
  papel TEXT CHECK (papel IN ('refeicao','proteina','gordura'))
)"""
OLD_ROTINA = """CREATE TABLE rotina (
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL, produto_id INTEGER NOT NULL REFERENCES produtos(id),
  porcoes REAL NOT NULL DEFAULT 1, refeicao TEXT, hora TEXT,
  dias TEXT NOT NULL CHECK (dias IN ('diario','treino')), ativo INTEGER NOT NULL DEFAULT 1, inicio TEXT NOT NULL
)"""


class MigrationTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(prefix="recomp-test-")
        os.environ["RECOMP_DATA"] = d
        self.path = os.path.join(d, "old.db")
        raw = sqlite3.connect(self.path)
        raw.execute(OLD_PRODUTOS)
        raw.execute(OLD_ROTINA)
        raw.execute("INSERT INTO produtos (id, nome, kcal, prot_g, papel) VALUES (7, 'Iogurte', 96, 14, 'proteina')")
        raw.execute("INSERT INTO rotina (nome, produto_id, dias, inicio) VALUES ('Iogurte', 7, 'diario', '2026-10-27')")
        raw.commit()
        raw.close()

    def test_migration_rebuilds_produtos(self):
        conn = db.connect(self.path)
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(produtos)")}
        self.assertTrue({"embalagem_desc", "porcoes_embalagem", "max_dia", "unidade"} <= cols)
        records.edit(conn, "produto", 7, {"papel": "lanche"})
        self.assertEqual(conn.execute("SELECT papel FROM produtos WHERE id=7").fetchone()[0], "lanche")
        self.assertEqual(conn.execute("SELECT prot_g FROM produtos WHERE id=7").fetchone()[0], 14)
        self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(conn.execute("SELECT produto_id FROM rotina").fetchone()[0], 7)
        self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_migration_adds_falha_to_series_as_to_failure(self):
        raw = sqlite3.connect(self.path)
        raw.execute("CREATE TABLE treinos (id INTEGER PRIMARY KEY, data TEXT NOT NULL, nome TEXT NOT NULL)")
        raw.execute("CREATE TABLE series (id INTEGER PRIMARY KEY, treino_id INTEGER NOT NULL REFERENCES treinos(id),"
                    " exercicio TEXT NOT NULL, ordem INTEGER, reps REAL, reps_texto TEXT, carga_kg REAL, obs TEXT)")
        raw.execute("INSERT INTO treinos VALUES (1, '2026-11-02', 'Q')")
        raw.execute("INSERT INTO series (treino_id, exercicio, reps, carga_kg) VALUES (1, 'Adutora', 10, 110)")
        raw.commit()
        raw.close()
        conn = db.connect(self.path)
        self.assertEqual(conn.execute("SELECT falha FROM series").fetchone()[0], 1)

    def test_migration_adds_carboidrato_to_papel(self):
        raw = sqlite3.connect(self.path)
        raw.execute("DROP TABLE rotina")
        raw.execute("DROP TABLE produtos")
        raw.execute(OLD_PRODUTOS.replace("'refeicao','proteina'", "'refeicao','lanche','proteina'"))
        raw.execute("INSERT INTO produtos (id, nome, kcal, prot_g) VALUES (4, 'Banana', 89, 1.1)")
        raw.commit()
        raw.close()
        conn = db.connect(self.path)
        records.edit(conn, "produto", 4, {"papel": "carboidrato"})
        self.assertEqual(conn.execute("SELECT papel FROM produtos WHERE id=4").fetchone()[0], "carboidrato")

    def test_migration_is_idempotent(self):
        db.connect(self.path).close()
        conn = db.connect(self.path)
        self.assertEqual(conn.execute("SELECT count(*) FROM produtos").fetchone()[0], 1)
        self.assertIn("'lanche'", conn.execute("SELECT sql FROM sqlite_master WHERE name='produtos'").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
