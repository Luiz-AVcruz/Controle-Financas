"""Conciliação de conta OFX, somente com extratos sintéticos."""
import tempfile
import unittest
from pathlib import Path

from extrato import preparar_extrato, revisar_extrato
from nucleo import Base


def ofx(rows, saldo='100.00'):
    items = ''.join(f'<STMTTRN><TRNTYPE>{kind}<DTPOSTED>{day}000000[-3:BRT]<TRNAMT>{value}<FITID>{fitid}<MEMO>{memo}</STMTTRN>'
                    for kind, day, value, fitid, memo in rows)
    return (f'<OFX><BANKMSGSRSV1><STMTTRNRS><STMTRS><CURDEF>BRL<ACCTID>conta-sintetica'
            f'<BANKTRANLIST><DTSTART>20261201000000[-3:BRT]<DTEND>20261231000000[-3:BRT]{items}</BANKTRANLIST>'
            f'<LEDGERBAL><BALAMT>{saldo}<DTASOF>20261231000000[-3:BRT]</LEDGERBAL></STMTRS></STMTTRNRS></BANKMSGSRSV1></OFX>')


class ExtratoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name); raiz = self.pasta / 'base'; raiz.mkdir()
        self.base = Base(raiz, self.pasta / 'backups'); self.base.iniciar()
        self.arquivo = self.pasta / 'conta.ofx'

    def revisar(self, rows):
        self.arquivo.write_text(ofx(rows), encoding='utf-8')
        return revisar_extrato(self.base, self.arquivo)

    def aplicar(self, leitura, escolhas):
        previa = preparar_extrato(self.base, self.arquivo, {'sha256': leitura['sha256'], 'revisao': leitura['revisao'], 'linhas': escolhas})
        self.base.aplicar(previa['lote'], self.arquivo.parent, previa['revisao'])
        return previa

    def test_classificacoes_somam_so_despesa_e_renda_e_separam_transferencias(self):
        l = self.revisar([('DEBIT', '20261203', '-12.50', 'a', 'Mercado'),
                          ('CREDIT', '20261204', '100.00', 'b', 'Salário'),
                          ('CREDIT', '20261205', '20.00', 'c', 'Transferência')])
        previa = self.aplicar(l, [{'acao': 'despesa', 'pessoal_centavos': 1250}, {'acao': 'renda'}, {'acao': 'transferencia'}])
        tipos = [r['tipo'] for r in previa['lote']['registros']]
        self.assertIn('cobranca', tipos); self.assertIn('renda', tipos)
        excluida = next(r for r in previa['lote']['registros'] if r['id'].startswith('extrato-'))
        self.assertEqual(excluida['tipo'], 'fonte')
        self.assertIn('Transferência entre contas', excluida['dados']['texto'])
        rs = self.base.exportar()['registros']
        self.assertEqual(sum(r['dados']['valor_centavos'] for r in rs.values() if r['tipo'] == 'renda'), 10000)

    def test_reembolso_divida_nao_gera_baixa_ajuste_ou_renda(self):
        l = self.revisar([('CREDIT', '20261204', '15.00', 'c', 'Acerto')])
        p = self.aplicar(l, [{'acao': 'devolucao'}])
        self.assertEqual(p['resumo']['rendas'], 0)
        self.assertFalse(any(r['tipo'] in ('ajuste', 'renda', 'liquidacao_acerto') for r in p['lote']['registros']))

    def criar_acertos(self, *acertos):
        origem = [{'fonte': 'fonte-acertos', 'localizador': 'Sintético'}]
        self.base.aplicar({'id': 'acertos', 'registros': [
            {'id': 'fonte-acertos', 'tipo': 'fonte', 'dados': {
                'natureza': 'declaracao', 'data': '2026-12-01', 'texto': 'Acertos sintéticos'}},
            *({'id': id_, 'tipo': 'acerto', 'dados': {
                'descricao': id_, 'pessoa': pessoa, 'valor_centavos': valor, 'moeda': 'BRL',
                'sentido': sentido, 'situacao': 'pendente', 'origens': origem}}
              for id_, pessoa, valor, sentido in acertos)]})

    def test_extrato_da_baixa_nos_acertos_escolhidos(self):
        self.criar_acertos(('a1', 'Colega', 3000, 'a_receber'), ('a2', 'Colega', 2000, 'a_receber'),
                           ('b1', 'Vizinha', 9000, 'a_receber'), ('c1', 'Colega', 1500, 'a_pagar'))
        l = self.revisar([('CREDIT', '20261204', '50.00', 'x', 'Pix de colega'),
                          ('CREDIT', '20261205', '40.00', 'y', 'Pix de vizinha'),
                          ('DEBIT', '20261206', '-15.00', 'z', 'Pix para colega')])
        self.assertEqual([x['sugestao_acertos'] for x in l['linhas']], [['a1', 'a2'], [], ['c1']])
        baixa = lambda *ids: {'acao': 'acerto', 'acertos': list(ids)}
        for escolha, erro in ((baixa('a1'), 'somam menos'), (baixa('a1', 'b1'), 'uma só pessoa'),
                              (baixa(), 'Escolha os acertos'), (baixa('c1'), 'Escolha os acertos'),
                              (baixa('a1', 'a1'), 'Escolha os acertos')):
            with self.assertRaisesRegex(ValueError, erro):
                self.aplicar(l, [escolha, baixa('b1'), baixa('c1')])
        p = self.aplicar(l, [baixa('a1', 'a2'), baixa('b1'), baixa('c1')])
        self.assertEqual((p['resumo']['acertos_baixados'], p['resumo']['valor_baixado_centavos']), (4, 10500))
        self.assertFalse(any(r['tipo'] in ('renda', 'cobranca', 'ajuste') for r in p['lote']['registros']))
        restantes = {a['id']: a['restante_centavos'] for a in self.base.acertos()['registros']}
        self.assertEqual(restantes, {'a1': 0, 'a2': 0, 'b1': 5000, 'c1': 0})
        self.assertTrue(revisar_extrato(self.base, self.arquivo)['ja_importado'])

    def test_dois_movimentos_nao_quitam_o_mesmo_acerto_duas_vezes(self):
        self.criar_acertos(('a1', 'Colega', 3000, 'a_receber'))
        l = self.revisar([('CREDIT', '20261204', '20.00', 'x', 'Pix'), ('CREDIT', '20261205', '10.00', 'y', 'Pix')])
        baixa = {'acao': 'acerto', 'acertos': ['a1']}
        self.aplicar(l, [baixa, baixa])
        self.assertEqual(self.base.acertos()['registros'][0]['restante_centavos'], 0)
        outro = self.revisar([('CREDIT', '20261206', '30.00', 'w', 'Pix')])
        self.assertEqual(outro['linhas'][0]['acertos'], [])

    def test_baixa_feita_no_app_e_vinculada_sem_repetir(self):
        from app_bridge import preparar
        self.criar_acertos(('a1', 'Colega', 3000, 'a_receber'), ('a2', 'Colega', 2000, 'a_receber'))
        for id_, valor in (('a1', 3000), ('a2', 2000)):
            self.base.aplicar(preparar(self.base, {'operacao': 'liquidar', 'id': id_, 'versao': 1, 'motivo': 'Pagou',
                                                  'valor_centavos': valor, 'data': '2026-12-04'})['lote'])
        l = self.revisar([('CREDIT', '20261205', '50.00', 'x', 'Pix'), ('CREDIT', '20261205', '50.00', 'y', 'Pix')])
        grupo, = l['linhas'][0]['baixas']
        escolha = {'acao': 'baixa', 'baixas': grupo['ids']}
        with self.assertRaisesRegex(ValueError, 'baixa compatível'):
            self.aplicar(l, [escolha, escolha])
        p = self.aplicar(l, [escolha, {'acao': 'pendente'}])
        self.assertEqual((p['resumo']['baixas_vinculadas'], p['resumo']['valor_baixado_centavos']), (2, 0))
        acertos = self.base.acertos()['registros']
        self.assertEqual([(a['liquidado_centavos'], len(a['liquidacoes'])) for a in acertos], [(3000, 1), (2000, 1)])
        outra = revisar_extrato(self.base, self.arquivo)
        self.assertEqual([(bool(x['existente']), x['conflito'], x['baixas']) for x in outra['linhas']],
                         [(True, False, []), (False, False, [])])

    def test_fitid_mesma_conta_deduplica_mesmo_com_descricao_diferente(self):
        l = self.revisar([('DEBIT', '20261203', '-12.50', 'id-reutilizado', 'Mercado')])
        self.aplicar(l, [{'acao': 'despesa', 'pessoal_centavos': None}])
        self.arquivo.write_text(ofx([('DEBIT', '20261203', '-12.50', 'id-reutilizado', 'Nome alterado')]), encoding='utf-8')
        outra = revisar_extrato(self.base, self.arquivo)
        self.assertTrue(outra['linhas'][0]['existente'])
        self.aplicar(outra, [{'acao': 'manter'}])
        self.assertEqual(sum(r['tipo'] == 'cobranca' for r in self.base.exportar()['registros'].values()), 1)

    def test_fitid_reutilizado_com_valor_diferente_marca_conflito(self):
        l = self.revisar([('DEBIT', '20261203', '-12.50', 'id-reutilizado', 'Mercado')])
        self.aplicar(l, [{'acao': 'despesa', 'pessoal_centavos': None}])
        self.arquivo.write_text(ofx([('DEBIT', '20261203', '-13.50', 'id-reutilizado', 'Mercado')]), encoding='utf-8')
        outra = revisar_extrato(self.base, self.arquivo)
        self.assertTrue(outra['linhas'][0]['existente'])
        self.assertTrue(outra['linhas'][0]['conflito'])
        self.aplicar(outra, [{'acao': 'manter'}])
        self.assertEqual(sum(r['tipo'] == 'cobranca' for r in self.base.exportar()['registros'].values()), 1)

    def test_reembolso_registra_a_parte_pessoal(self):
        l = self.revisar([('CREDIT', '20261204', '50.00', 'r1', 'Loja'), ('CREDIT', '20261205', '20.00', 'r2', 'Outra loja')])
        with self.assertRaisesRegex(ValueError, 'parte pessoal do reembolso'):
            self.aplicar(l, [{'acao': 'reembolso', 'pessoal_centavos': 5001}, {'acao': 'pendente'}])
        self.aplicar(l, [{'acao': 'reembolso', 'pessoal_centavos': 3000}, {'acao': 'reembolso'}])
        mes = self.base.mes('2026-12')
        self.assertEqual((mes['ajustes_centavos'], mes['terceiros_centavos']), (-3000, -2000))
        self.assertEqual([x['descricao'] for x in mes['fora_do_total']], ['Outra loja'])

    def test_fitid_repetido_no_mesmo_extrato_identifica_cada_linha(self):
        pix = ('DEBIT', '20261203', '-10.00', 'repetido', 'Pix')
        tarifa = ('DEBIT', '20261203', '-0.38', 'repetido', 'Tarifa do Pix')
        self.aplicar(self.revisar([pix, tarifa]), [{'acao': 'despesa', 'pessoal_centavos': 1000}, {'acao': 'ignorar'}])
        self.assertEqual(self.base.mes('2026-12')['total_conhecido_centavos'], 1000)
        self.assertTrue(revisar_extrato(self.base, self.arquivo)['ja_importado'])
        for linhas in ([pix], [tarifa]):
            linha = self.revisar(linhas)['linhas'][0]
            self.assertTrue(linha['existente'])
            self.assertFalse(linha['conflito'])

    def test_fitid_repetido_depois_reconhece_a_linha_ja_conciliada(self):
        pix = ('DEBIT', '20261203', '-10.00', 'repetido', 'Pix')
        self.aplicar(self.revisar([pix]), [{'acao': 'despesa', 'pessoal_centavos': 1000}])
        l = self.revisar([('DEBIT', '20261203', '-0.38', 'repetido', 'Tarifa do Pix'), pix])
        self.assertEqual([bool(x['existente']) for x in l['linhas']], [False, True])
        self.assertEqual([x['revisar_fitid'] for x in l['linhas']], [True, False])
        self.aplicar(l, [{'acao': 'despesa', 'pessoal_centavos': 38}, {'acao': 'manter'}])
        self.assertEqual(self.base.mes('2026-12')['total_conhecido_centavos'], 1038)
        self.assertTrue(revisar_extrato(self.base, self.arquivo)['ja_importado'])

    def test_linha_pendente_pode_ser_reavaliada_no_mesmo_arquivo(self):
        l = self.revisar([('DEBIT', '20261203', '-12.50', 'a', 'Mercado'), ('CREDIT', '20261204', '15.00', 'b', 'Entrada')])
        self.aplicar(l, [{'acao': 'pendente'}, {'acao': 'renda'}])
        novamente = revisar_extrato(self.base, self.arquivo)
        self.assertFalse(novamente['ja_importado'])
        self.assertIsNone(novamente['linhas'][0]['existente'])
        self.assertTrue(novamente['linhas'][1]['existente'])

    def test_contas_de_bancos_distintos(self):
        texto = ofx([('DEBIT','20261203','-10.00','a','Mercado')])
        for banco in ('001','002'):
            self.arquivo.write_text(texto.replace('<ACCTID>',f'<BANKID>{banco}<ACCTID>'))
            leitura = revisar_extrato(self.base, self.arquivo)
            self.assertIsNone(leitura['linhas'][0]['existente'])
            self.assertFalse(leitura['linhas'][0]['candidatos'])
            self.aplicar(leitura, [{'acao':'despesa'}])

    def test_vinculo_e_sha_antigo_validado(self):
        self.revisar([('DEBIT', '20261203', '-12.50', 'a', 'Mercado')])
        rid = 'cobranca-sintetica'
        lote = {'id': 'lote-sintetico', 'registros': [
            {'id': 'fonte-sintetica', 'tipo': 'fonte', 'dados': {'natureza': 'declaracao', 'data': '2026-12-03', 'texto': 'teste'}},
            {'id': rid, 'tipo': 'cobranca', 'dados': {'descricao': 'Mercado', 'data': '2026-12-03', 'meio': 'direto', 'valor_centavos': 1250, 'moeda': 'BRL', 'evidencia': 'informada', 'origens': [{'fonte': 'fonte-sintetica', 'localizador': 'teste'}], 'pessoal_centavos': None}},
        ]}
        self.base.aplicar(lote)
        l = revisar_extrato(self.base, self.arquivo)
        self.assertEqual(l['linhas'][0]['candidatos'][0]['id'], rid)
        p = self.aplicar(l, [{'acao': 'vincular', 'registro': rid}])
        self.assertEqual(sum(r['id'] == rid for r in p['lote']['registros']), 1)
        with self.assertRaisesRegex(ValueError, 'mudou'):
            preparar_extrato(self.base, self.arquivo, {'sha256': '0' * 64, 'revisao': l['revisao'], 'linhas': [{'acao': 'manter'}]})


if __name__ == '__main__':
    unittest.main()
