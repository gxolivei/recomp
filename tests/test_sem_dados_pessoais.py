"""Leak guard, two checks over every tracked file:
- no term from the owner's private list (data/termos-proibidos.txt, which git ignores);
- no body measurement from the owner's own database (data/recomp.db): a weigh-in or an assessment value with
  decimals, written either way (75.5 or 75,5).
Without the list or the database (a fresh clone) there is nothing to check, so each test skips."""
import re
import sqlite3
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LISTA = ROOT / "data" / "termos-proibidos.txt"


def termos() -> list[str]:
    linhas = LISTA.read_text(encoding="utf-8").splitlines()
    return [t.strip() for t in linhas if t.strip() and not t.lstrip().startswith("#")]


BANCO = ROOT / "data" / "recomp.db"
MEDIDAS = (("pesos", ("kg",)),
           ("avaliacoes", ("peso_kg", "gord_pct", "gord_kg", "magra_kg", "ossea_kg", "residual_kg", "muscular_kg")))


def _arquivos(raiz: Path):
    out = subprocess.run(["git", "ls-files", "-z"], cwd=raiz, capture_output=True, check=True).stdout.split(b"\0")
    for nome in filter(None, out):
        p = raiz / nome.decode()
        if p.is_file():
            yield nome.decode(), p.read_bytes().decode("utf-8", errors="ignore")


def vazamentos(raiz: Path, lista: list[str]) -> list[str]:
    """`arquivo: termo` for every tracked file of `raiz` that contains a term (any case)."""
    return [f"{nome}: {t}" for nome, texto in _arquivos(raiz) for t in lista if t.casefold() in texto.casefold()]


def medidas(banco: Path) -> set[str]:
    """The owner's measurements with decimals (whole numbers are too common to mean anything), as text."""
    conn = sqlite3.connect(f"file:{banco}?mode=ro", uri=True)
    try:
        vals = {v for tabela, cols in MEDIDAS for c in cols
                for (v,) in conn.execute(f"SELECT {c} FROM {tabela} WHERE {c} IS NOT NULL")}
    finally:
        conn.close()
    return {f"{v:g}" for v in vals if isinstance(v, float) and v != int(v)}


def numeros_vazados(raiz: Path, valores: set[str]) -> list[str]:
    achados = []
    for nome, texto in _arquivos(raiz):
        for v in valores:
            padrao = rf"(?<![\d.,-]){re.escape(v).replace(r'\.', '[.,]')}(?![\d])"
            if re.search(padrao, texto):
                achados.append(f"{nome}: {v}")
    return achados


class SemDadosPessoaisTest(unittest.TestCase):
    def test_nenhum_termo_pessoal_no_git(self):
        if not LISTA.exists():
            self.skipTest("sem data/termos-proibidos.txt")
        achados = vazamentos(ROOT, termos())
        self.assertEqual(achados, [], "dados pessoais em arquivos do git:\n" + "\n".join(achados))

    def test_nenhuma_medida_do_banco_no_git(self):
        if not BANCO.exists():
            self.skipTest("sem data/recomp.db")
        achados = numeros_vazados(ROOT, medidas(BANCO))
        self.assertEqual(achados, [], "medidas do banco em arquivos do git:\n" + "\n".join(sorted(achados)))


if __name__ == "__main__":
    unittest.main()
