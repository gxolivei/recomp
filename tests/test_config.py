import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from recomp import config


class ConfigTest(unittest.TestCase):
    def test_config_padrao_e_arquivo(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"RECOMP_DATA": d}):
            self.assertEqual(config.carregar(), {"fuso": "America/Sao_Paulo", "avaliador": None})
            Path(d, "config.json").write_text(json.dumps({"avaliador": "Dra. Ana", "fuso": "America/Manaus"}))
            self.assertEqual(config.carregar(), {"fuso": "America/Manaus", "avaliador": "Dra. Ana"})
            Path(d, "config.json").write_text("{quebrado")
            with self.assertRaises(ValueError):
                config.carregar()


if __name__ == "__main__":
    unittest.main()
