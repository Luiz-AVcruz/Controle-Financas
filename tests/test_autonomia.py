"""Fluxos locais do aplicativo com arquivos e bases sintéticos."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app_bridge import aplicar, consultar, preparar
from nucleo import Base, hashfile, restaurar
from ofx import preparar_fatura, revisar_fatura
from test_ofx import fixture


class AutonomiaTest(unittest.TestCase):
    vencimento = '2026-12-09'

    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        raiz = self.pasta / 'base'
        raiz.mkdir()
        self.b = Base(raiz, self.pasta / 'backups')
        self.b.iniciar()
        self.arquivo = self.pasta / 'exemplo.ofx'

    def cadastrar(self, operacao, **dados):
        lote = preparar(self.b, dict(operacao=operacao, **dados))['lote']
        aplicar(self.b, lote)
        return lote['registros'][-1]['id']

    def preparar_ofx(self, escolhas, aceitar=False):
        leitura = revisar_fatura(self.b, self.arquivo, self.vencimento)
        return preparar_fatura(self.b, self.arquivo, {
            'linhas': escolhas, 'revisao': leitura['revisao'], 'sha256': leitura['sha256'],
            'vencimento': self.vencimento, 'aceitar_diferenca': aceitar,
        })

    def aplicar_ofx(self, previa):
        return aplicar(self.b, previa['lote'], self.pasta, previa['revisao'])

    def tornar_origem_ofx_legada(self):
        rs = self.b.exportar()['registros']
        rid = next(i for i, r in rs.items() if i.startswith('tx-'))
        registro = rs[rid]
        dados = copy.deepcopy(registro['dados'])
        localizador = dados['origens'][0]['localizador']
        identidade = localizador.rsplit('; identidade OFX ', 1)[1]
        dados['origens'][0]['localizador'] = f'STMTTRN #1; FITID x; identidade OFX {identidade}'
        self.b.aplicar({'id': 'fixture-origem-ofx-legada', 'registros': [
            {'id': rid, 'tipo': registro['tipo'], 'dados': dados,
             'versao_esperada': registro['versao'], 'motivo': 'Fixture legado'}
        ]})

    def test_posicao_sem_fatura_e_anulacao_com_auditoria(self):
        foto = self.cadastrar('criar_posicao', descricao='Saldo de abertura',
                              data='2026-11-14', ativos=[{'nome': 'Carteira', 'valor_centavos': 5000}])
        ajuste = self.cadastrar('criar_ajuste', descricao='Estorno avulso', natureza='estorno',
                                data='2026-11-14', meio='direto', valor_centavos=900,
                                pessoal_centavos=None)
        dados = consultar(self.b, '2026-11')
        self.assertEqual(dados['posicoes'][0]['id'], foto)
        self.assertNotIn('ativos_menos_fatura_informada_centavos', dados['posicoes'][0])
        self.assertEqual(dados['registros'][ajuste]['dados']['valor_centavos'], -900)
        cancelar = preparar(self.b, dict(operacao='anular', id=ajuste, versao=1, motivo='Lançamento duplicado'))
        aplicar(self.b, cancelar['lote'])
        self.assertEqual(self.b.mes('2026-11')['total_integral_centavos'], 0)
        arquivo = Path(self.b.backup()['arquivo'])
        self.assertFalse(arquivo.with_suffix('.gz.sha256').exists())
        # Um backup antigo com checksum externo também pode ser aberto.
        arquivo.with_suffix('.gz.sha256').write_text(hashfile(arquivo) + '  ' + arquivo.name)
        copia = self.pasta / 'recuperada'
        restaurar(arquivo, copia, exigir_base=True)
        recuperada = Base(copia, self.b.backups)
        self.assertEqual(recuperada.exportar(), self.b.exportar())
        lote = preparar(recuperada, dict(operacao='criar_categoria', nome='Após restaurar'))['lote']
        self.assertTrue(aplicar(recuperada, lote)['aplicado'])

    def test_parcela_sem_responsabilidade_pode_virar_cobranca(self):
        compra = self.cadastrar('criar_compra', descricao='Compra parcelada', data='2026-11-14',
                                primeiro_vencimento=self.vencimento, parcelas=2,
                                valor_centavos=2000, pessoal_centavos=None)
        estado = consultar(self.b, '2026-12')
        evento = next(x for x in estado['analises'][0]['fora_total'] if x['id_registro']==compra)
        self.assertEqual(evento['parcela'], 1)
        cobranca = self.cadastrar('registrar_previsao', id=compra, versao=1, parcela=evento['parcela'],
                                   data='2026-11-14', meio='cartao', valor_centavos=1000, pessoal_centavos=None)
        self.assertEqual(self.b.exportar()['registros'][cobranca]['dados']['compra'], compra)
        self.assertEqual(self.b.mes('2026-12')['total_integral_centavos'], 1000)

    def test_backup_preserva_link_relativo_e_metadados(self):
        arquivo = self.b.raiz / 'referencia.txt'
        arquivo.write_text('Exemplo')
        link = self.b.raiz / 'atalho'
        link.symlink_to(arquivo.name)
        copia = self.pasta / 'copia'
        restaurar(self.b.backup()['arquivo'], copia, exigir_base=True)
        self.assertEqual((copia / link.name).readlink(), Path(arquivo.name))
        self.assertEqual((copia / link.name).read_text(), 'Exemplo')
        self.assertAlmostEqual((copia / arquivo.name).stat().st_mtime, arquivo.stat().st_mtime, places=3)

    def test_conciliacao_preserva_rateio_acerto_e_previsao(self):
        compromisso = self.cadastrar('criar_compromisso', descricao='Mensalidade', inicio=self.vencimento,
                                     periodicidade_meses=1, valor_centavos=50, pessoal_centavos=50)
        self.cadastrar('criar_despesa', descricao='Compra digitada', data='2026-11-14', meio='cartao',
                       vencimento=self.vencimento, valor_centavos=1000, pessoal_centavos=600,
                       acertos=[{'pessoa': 'Pessoa fictícia', 'valor_centavos': 400}])
        rs = self.b.exportar()['registros']
        acerto = next(r for r in rs.values() if r['tipo'] == 'acerto')
        compra = acerto['dados']['cobranca']
        cat = self.cadastrar('criar_categoria', nome='Teste')
        self.cadastrar('classificar', ids=[compra], versoes={compra: 1}, categoria_id=cat)
        extra = (
            '<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261114<TRNAMT>-0.50<FITID>x<MEMO>Mensalidade</STMTTRN>'
            '<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261114<TRNAMT>1.00<FITID>x<MEMO>Crédito a confirmar</STMTTRN>'
            '<STMTTRN><TRNTYPE>CREDIT<DTPOSTED>20261114<TRNAMT>10.00<FITID>p<MEMO>Pagamento recebido</STMTTRN>'
        )
        texto = fixture(extra=extra)
        self.arquivo.write_text(texto)
        leitura = revisar_fatura(self.b, self.arquivo, self.vencimento)
        self.assertEqual([r['sugestao'] for r in leitura['linhas']], ['', 'cobranca', '', 'pagamento'])
        self.assertEqual(leitura['previsoes'][0]['id_registro'], compromisso)
        escolhas = [
            {'acao': 'vincular', 'registro': compra},
            {'acao': 'cobranca', 'pessoal_centavos': 50, 'previsao': 0},
            {'acao': 'estorno'},
            {'acao': 'pagamento'},
        ]
        with self.assertRaisesRegex(ValueError, 'Confirme a diferença'):
            self.preparar_ofx(escolhas)
        self.aplicar_ofx(self.preparar_ofx(escolhas, aceitar=True))
        rs = self.b.exportar()['registros']
        self.assertEqual(rs[compra]['dados']['pessoal_centavos'], 600)
        self.assertEqual(rs[compra]['dados']['categoria_id'], cat)
        self.assertTrue(any(r == acerto for r in rs.values()))
        self.assertIsNone(next(r for r in rs.values() if r['tipo'] == 'ajuste')['dados']['pessoal_centavos'])
        mes = self.b.mes('2026-12')
        self.assertEqual(mes['total_integral_centavos'], 950)
        self.assertEqual(mes['total_conhecido_centavos'], 650)
        self.assertFalse(any(x['data'] == self.vencimento for x in mes['previsoes_mes_e_tres_seguintes']))
        self.assertEqual(revisar_fatura(self.b, self.arquivo, self.vencimento), {'ja_importado': True})

        self.arquivo.write_text(texto.replace('<BALAMT>-10.00', '<BALAMT>-9.50'))
        sobreposta = revisar_fatura(self.b, self.arquivo, self.vencimento)
        self.assertEqual([bool(r['existente']) for r in sobreposta['linhas']], [True, True, True, False])
        self.aplicar_ofx(self.preparar_ofx([{'acao': 'manter'}]*3 + [{'acao': 'pagamento'}]))
        self.assertEqual(self.b.mes('2026-12')['total_integral_centavos'], 950)
        with self.assertRaisesRegex(ValueError, 'vencimento'):
            revisar_fatura(self.b, self.arquivo, '2027-01-09')

    def test_previa_expirada_arquivo_mudado_e_falha_de_backup_bloqueiam(self):
        self.arquivo.write_text(fixture())
        escolhas = [{'acao': 'cobranca'}]
        previa = self.preparar_ofx(escolhas)
        antes = copy.deepcopy(self.b.exportar())
        self.arquivo.write_text(fixture(descricao='Outro arquivo'))
        with self.assertRaisesRegex(ValueError, 'mudou desde a revisão'):
            self.aplicar_ofx(previa)
        self.assertEqual(self.b.exportar(), antes)
        self.arquivo.write_text(fixture())
        with patch.object(self.b, '_backup', side_effect=OSError('Disco indisponível')):
            with self.assertRaisesRegex(OSError, 'Disco indisponível'):
                self.aplicar_ofx(previa)
        self.assertEqual(self.b.exportar(), antes)
        self.cadastrar('criar_categoria', nome='Revisão concorrente')
        with self.assertRaisesRegex(ValueError, 'base mudou'):
            self.aplicar_ofx(previa)
        self.assertEqual(self.b.mes('2026-12')['total_integral_centavos'], 0)

    def test_troca_de_ofx_com_mesmo_valor_e_numero_de_linhas_bloqueia_previa(self):
        self.arquivo.write_text(fixture())
        leitura = revisar_fatura(self.b, self.arquivo, self.vencimento)
        self.arquivo.write_text(fixture(fitid='outro', descricao='Outra loja'))
        with self.assertRaisesRegex(ValueError, 'fatura mudou'):
            preparar_fatura(self.b, self.arquivo, {
                'vencimento': self.vencimento, 'revisao': leitura['revisao'],
                'sha256': leitura['sha256'], 'linhas': [{'acao': 'cobranca'}],
            })

    def test_conclui_linha_pendente_sem_recriar_fatura(self):
        self.arquivo.write_text(fixture())
        self.aplicar_ofx(self.preparar_ofx([{'acao': 'pendente'}], aceitar=True))
        self.aplicar_ofx(self.preparar_ofx([{'acao': 'cobranca'}]))
        faturas = [r for r in self.b.exportar()['registros'].values() if r['tipo']=='fatura']
        self.assertEqual(len(faturas), 1)
        self.assertEqual(faturas[0]['dados']['linhas_pendentes'], 0)

    def test_fitid_igual_com_valor_corrigido_exige_revisao(self):
        self.arquivo.write_text(fixture())
        self.aplicar_ofx(self.preparar_ofx([{'acao': 'cobranca', 'pessoal_centavos': 1000}]))

        self.arquivo.write_text(fixture(valor='-12.00'))
        linha = revisar_fatura(self.b, self.arquivo, self.vencimento)['linhas'][0]
        self.assertTrue(linha['revisar_fitid'])
        self.assertIsNone(linha['existente'])
        self.assertFalse(linha['conflito'])
        self.assertEqual(linha['sugestao'], '')
        self.assertEqual(linha['candidatos'], [])
        with self.assertRaisesRegex(ValueError, 'Classifique o movimento'):
            self.preparar_ofx([{}], aceitar=True)
        self.aplicar_ofx(self.preparar_ofx([{'acao': 'cobranca', 'pessoal_centavos': 1200}], aceitar=True))
        self.assertEqual(self.b.mes('2026-12')['total_integral_centavos'], 2200)

    def test_data_corrigida_manualmente_exige_revisao_ao_reimportar_mesma_linha(self):
        self.arquivo.write_text(fixture())
        self.aplicar_ofx(self.preparar_ofx([{'acao': 'cobranca', 'pessoal_centavos': 1000}]))
        rs = self.b.exportar()['registros']
        rid = next(i for i in rs if i.startswith('tx-'))
        correcao = preparar(self.b, dict(operacao='editar', id=rid, versao=rs[rid]['versao'],
                                         patch={'data': '2026-11-15'}, motivo='Corrigir data da cobrança'))
        aplicar(self.b, correcao['lote'])

        self.arquivo.write_text(fixture().replace('20261202000000', '20261204000000'))
        linha = revisar_fatura(self.b, self.arquivo, self.vencimento)['linhas'][0]
        self.assertEqual(linha['existente'], rid)
        self.assertTrue(linha['conflito'])
        self.assertEqual(linha['sugestao'], 'pendente')

    def test_fitid_reutilizado_com_data_nova_pode_ser_confirmado(self):
        self.arquivo.write_text(fixture())
        self.aplicar_ofx(self.preparar_ofx([{'acao': 'cobranca', 'pessoal_centavos': 1000}]))

        self.arquivo.write_text(fixture(valor='-12.00').replace('20261114000000', '20261115000000'))
        linha = revisar_fatura(self.b, self.arquivo, self.vencimento)['linhas'][0]
        self.assertTrue(linha['revisar_fitid'])
        self.assertEqual(linha['registros_fitid_suspeitos'], [
            {'descricao': 'Loja', 'data': '2026-11-14', 'valor_centavos': 1000}
        ])
        self.assertEqual(linha['candidatos'], [])
        self.assertIsNone(linha['existente'])
        self.aplicar_ofx(self.preparar_ofx([{'acao': 'cobranca', 'pessoal_centavos': 1200}], aceitar=True))
        self.assertEqual(self.b.mes('2026-12')['total_integral_centavos'], 2200)

    def test_fitid_legado_deriva_conta_da_fonte_arquivada(self):
        self.arquivo.write_text(fixture())
        self.aplicar_ofx(self.preparar_ofx([{'acao': 'cobranca', 'pessoal_centavos': 1000}]))
        self.tornar_origem_ofx_legada()

        self.arquivo.write_text(fixture(valor='-12.00'))
        linha = revisar_fatura(self.b, self.arquivo, self.vencimento)['linhas'][0]
        self.assertTrue(linha['revisar_fitid'])

    def test_fitid_legado_nao_cruza_contas_diferentes(self):
        self.arquivo.write_text(fixture())
        self.aplicar_ofx(self.preparar_ofx([{'acao': 'cobranca', 'pessoal_centavos': 1000}]))
        self.tornar_origem_ofx_legada()

        self.arquivo.write_text(fixture(valor='-12.00').replace('conta-ficticia', 'outra-conta'))
        linha = revisar_fatura(self.b, self.arquivo, self.vencimento)['linhas'][0]
        self.assertFalse(linha['revisar_fitid'])
        self.assertEqual(linha['sugestao'], 'cobranca')

    def test_fitid_legado_sem_fonte_arquivada_nao_gera_alerta(self):
        self.arquivo.write_text(fixture())
        self.aplicar_ofx(self.preparar_ofx([{'acao': 'cobranca', 'pessoal_centavos': 1000}]))
        self.tornar_origem_ofx_legada()
        rs = self.b.exportar()['registros']
        rid = next(i for i in rs if i.startswith('tx-'))
        fonte = rs[rs[rid]['dados']['origens'][0]['fonte']]
        (self.b.raiz/fonte['dados']['armazenado']).unlink()

        self.arquivo.write_text(fixture(valor='-12.00'))
        linha = revisar_fatura(self.b, self.arquivo, self.vencimento)['linhas'][0]
        self.assertFalse(linha['revisar_fitid'])
