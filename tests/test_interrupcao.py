"""Interrupção abrupta entre o registro e a auditoria do lote."""

import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from nucleo import Base


class InterrupcaoTest(unittest.TestCase):
    @unittest.skipUnless(hasattr(signal, "SIGKILL"), "Requer SIGKILL")
    def test_sigkill_durante_lote_reverte_toda_a_transacao(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp) / "base"
            raiz.mkdir(mode=0o700)
            base = Base(raiz, Path(tmp) / "backups")
            base.iniciar()
            script = """
import os, signal, sys
import nucleo

base = nucleo.Base(sys.argv[1], sys.argv[2])
# aplicar chama hoje() ao criar a auditoria após inserir o primeiro registro.
nucleo.hoje = lambda: os.kill(os.getpid(), signal.SIGKILL)
dados = {"natureza": "declaracao", "data": "2026-11-01", "texto": "Teste"}
base.aplicar({"id": "interrompido", "registros": [
    {"id": chave, "tipo": "fonte", "dados": dados} for chave in ("a", "b")
]})
"""
            processo = subprocess.run(
                [sys.executable, "-B", "-c", script, str(raiz), str(base.backups)],
                cwd=Path(__file__).resolve().parents[1],
                timeout=15,
            )
            self.assertEqual(processo.returncode, -signal.SIGKILL)
            estado = base.exportar()
            self.assertEqual(estado["registros"], {})
            self.assertEqual(estado["auditoria"], [])
            self.assertEqual(estado["lotes"], [])
            self.assertTrue(base.verificar()["integridade"])
