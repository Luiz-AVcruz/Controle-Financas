import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

from nucleo import Base


@unittest.skipUnless(importlib.util.find_spec('mcp'), 'SDK opcional do MCP')
class ServidorTest(unittest.IsolatedAsyncioTestCase):
    async def test_consulta_previa_sem_gravacao(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        with tempfile.TemporaryDirectory() as tmp:
            base = Base(Path(tmp)/'base', Path(tmp)/'backups')
            base.raiz.mkdir()
            base.iniciar()
            antes = base.exportar()
            script = Path(__file__).resolve().parents[1]/'financas_mcp.py'
            params = StdioServerParameters(command=sys.executable, args=[
                '-B', str(script), '--raiz', str(base.raiz), '--backups', str(base.backups)])
            async with stdio_client(params) as io, ClientSession(*io) as cliente:
                await cliente.initialize()
                ferramentas = await cliente.list_tools()
                self.assertEqual({t.name for t in ferramentas.tools}, {'consultar', 'previa'})
                renda = await cliente.call_tool('consultar', {'consulta': 'renda', 'mes': '2026-11'})
                self.assertFalse(renda.isError)
                self.assertIsNone(renda.structuredContent['total_centavos'])
                previa = await cliente.call_tool('previa', {'pedido': {
                    'operacao':'criar_categoria', 'nome':'Teste'}})
                self.assertFalse(previa.isError)
                self.assertEqual(previa.structuredContent['previa'][0]['depois']['nome'], 'Teste')
                invalido = await cliente.call_tool('consultar', {'consulta':'aplicar'})
                self.assertTrue(invalido.isError)
            self.assertEqual(base.exportar(), antes)
