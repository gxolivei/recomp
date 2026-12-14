import contextlib
import io
import json
import os
import tempfile
import unittest

from recomp.cli import main
from tests.helpers import temp_conn


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class CliTest(unittest.TestCase):
    def setUp(self):
        temp_conn().close()
        os.environ["RECOMP_DB"] = os.path.join(os.environ["RECOMP_DATA"], "test.db")

    def tearDown(self):
        os.environ.pop("RECOMP_DB", None)

    def test_add_and_list_roundtrip(self):
        code, out, _ = run("add", "peso", '{"data":"2026-10-27","kg":"80,4","fonte":"informado","confianca":"alta"}')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["id"], "2026-10-27")
        code, out, _ = run("list", "peso")
        self.assertEqual(json.loads(out)[0]["kg"], 80.4)

    def test_validation_error_exit_code_2(self):
        code, _, err = run("add", "peso", '{"kg":80.4}')
        self.assertEqual(code, 2)
        self.assertIn("erro", json.loads(err))

    def test_edit_and_rm(self):
        run("add", "peso", '{"data":"2026-10-27","kg":80.4,"fonte":"informado","confianca":"alta"}')
        run("edit", "peso", "2026-10-27", '{"kg":82.1}')
        self.assertEqual(json.loads(run("list", "peso")[1])[0]["kg"], 82.1)
        run("rm", "peso", "2026-10-27")
        self.assertEqual(json.loads(run("list", "peso")[1]), [])

    def test_estoque_command(self):
        pid = json.loads(run("add", "produto", '{"nome":"Ovo","kcal":61,"fonte":"rotulo","confianca":"alta"}')[1])["id"]
        code, out, _ = run("add", "estoque", json.dumps({"data": "2026-10-27", "produto_id": pid, "tipo": "contagem",
                                                          "porcoes": 12, "fonte": "informado", "confianca": "alta"}))
        self.assertEqual(code, 0)
        self.assertIn("resumo", json.loads(out))
        code, out, _ = run("estoque")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["itens"][0]["saldo"], 12.0)

    def test_importar_is_atomic(self):
        path = tempfile.mktemp(suffix=".json")
        with open(path, "w") as f:
            json.dump([
                {"tipo": "peso", "dados": {"data": "2026-10-26", "kg": 82, "fonte": "informado", "confianca": "alta"}},
                {"tipo": "peso", "dados": {"kg": 81}},
            ], f)
        code, _, _ = run("importar", path)
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(run("list", "peso")[1]), [])

    def test_importar_refs_and_pular(self):
        path = tempfile.mktemp(suffix=".json")
        with open(path, "w") as f:
            json.dump([
                {"tipo": "produto", "ref": "whey", "dados": {"nome": "Whey", "kcal": 108, "prot_g": 27,
                                                            "fonte": "rotulo", "confianca": "alta"}},
                {"tipo": "rotina", "ref": "shake", "dados": {"nome": "Whey do café", "produto_id": "@whey", "inicio": "2026-10-26",
                                                             "dias": "diario"}},
                {"tipo": "pular_rotina", "dados": {"data": "2026-10-27", "rotina_id": "@shake"}},
            ], f)
        code, out, err = run("importar", path)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(run("resumo", "--data", "2026-10-26")[1])["totais"]["kcal"], 108)
        self.assertEqual(json.loads(run("resumo", "--data", "2026-10-27")[1])["totais"]["kcal"], 0)
        bad = tempfile.mktemp(suffix=".json")
        with open(bad, "w") as f:
            json.dump([{"tipo": "rotina", "dados": {"nome": "x", "produto_id": "@nada", "dias": "diario"}}], f)
        self.assertEqual(run("importar", bad)[0], 2)


if __name__ == "__main__":
    unittest.main()
