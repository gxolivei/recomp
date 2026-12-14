"""Local settings of this install (`data/config.json`, never in git), with defaults.

{"fuso": "America/Sao_Paulo", "avaliador": "Dra. Ana"}: the time zone that decides what "today" is, and the
name of whoever does the body assessments (shown next to them; optional).
"""
import json

from recomp import db

PADRAO = {"fuso": "America/Sao_Paulo", "avaliador": None}


def carregar() -> dict:
    p = db.data_dir() / "config.json"
    if not p.exists():
        return dict(PADRAO)
    try:
        dados = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValueError(f"data/config.json inválido: {e}") from None
    return {**PADRAO, **{k: v for k, v in dados.items() if k in PADRAO}}
