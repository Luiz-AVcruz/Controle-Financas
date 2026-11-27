"""Parser OFX: fixtures sintéticas; nenhuma leitura de dados do usuário."""
import tempfile
from pathlib import Path
import unittest
from ofx import ler_ofx

def fixture(valor='-10.00', fitid='x', descricao='Loja', extra=''):
    row=f'<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261114000000[-3:BRT]<TRNAMT>{valor}<FITID>{fitid}<MEMO>{descricao}</STMTTRN>'
    return f'<OFX><CCSTMTRS><ACCTID>conta-ficticia<CURDEF>BRL<BANKTRANLIST><DTSTART>20261102000000[-3:BRT]<DTEND>20261202000000[-3:BRT]{row}{extra}</BANKTRANLIST><LEDGERBAL><BALAMT>-10.00<DTASOF>20261202000000[-3:BRT]</LEDGERBAL></CCSTMTRS></OFX>'


class OFXTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name)/'fatura-exemplo.ofx'

    def test_centavos_exatos_data_e_entidades(self):
        self.p.write_text(fixture(descricao='Loja A &amp; B'))
        r=ler_ofx(self.p)
        self.assertEqual(r['transacoes'][0]['valor_centavos'],-1000)
        self.assertEqual(r['transacoes'][0]['descricao'],'Loja A & B')
        self.assertEqual(r['transacoes'][0]['data'],'2026-11-14')
        self.assertNotIn('conta-ficticia',r['conta_hash'])

    def test_truncamento_duplicacao_centavo_fracionario_rejeitados(self):
        for v in (fixture()[:-6],fixture(valor='-1.001'),fixture(extra='<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261114000000[-3:BRT]<TRNAMT>-10.00<FITID>x<MEMO>Loja</STMTTRN>')):
            self.p.write_text(v)
            with self.assertRaises(ValueError): ler_ofx(self.p)
