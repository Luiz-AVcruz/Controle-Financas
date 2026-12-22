"""Avisos conferidos, pendências e fotografias antigas de faturas, com dados sintéticos."""
import copy
import tempfile
import unittest
from pathlib import Path

from app_bridge import aplicar, consultar, preparar
from nucleo import Base

ORIGEM = [{'fonte': 'fala', 'localizador': 'declaração sintética'}]


def cobranca(id_, valor, **extra):
    return dict(id=id_, tipo='cobranca', dados=dict(
        descricao='Compra ' + id_, data='2026-12-01', vencimento='2027-01-09', meio='cartao', moeda='BRL',
        valor_centavos=valor, pessoal_centavos=valor, contexto='Teste', origens_contexto=ORIGEM,
        origens=ORIGEM, evidencia='informada', **extra))


def fatura(id_, total, itens, **extra):
    return dict(id=id_, tipo='fatura', dados=dict(
        descricao='Fatura sintética', vencimento='2027-01-09', total_centavos=total,
        componentes=[{'registro': i} for i in itens], origens=[{'fonte': extra.pop('fonte', 'fala'), 'localizador': 'x'}], **extra))


class ConferenciaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        raiz = Path(tmp.name) / 'base'; raiz.mkdir()
        self.b = Base(raiz, Path(tmp.name) / 'backups'); self.b.iniciar(); self.n = 0
        self.gravar({'id': 'fala', 'tipo': 'fonte', 'dados': {'natureza': 'declaracao', 'data': '2026-12-01', 'texto': 'Exemplo.'}},
                    {'id': 'fala2', 'tipo': 'fonte', 'dados': {'natureza': 'declaracao', 'data': '2026-12-05', 'texto': 'Exemplo.'}},
                    cobranca('a', 1000), cobranca('b', 500))

    def gravar(self, *itens):
        self.n += 1
        self.b.aplicar({'id': f'lote-{self.n}', 'registros': list(itens)})

    def corrigir(self, id_, **campos):
        r = self.b.exportar()['registros'][id_]
        self.gravar(dict(id=id_, tipo=r['tipo'], dados=dict(r['dados'], **campos), versao_esperada=r['versao'], motivo='Correção'))

    def salvar(self, **pedido):
        aplicar(self.b, preparar(self.b, pedido)['lote'])

    def divergencias(self):
        return [a for a in self.b.verificar()['avisos'] if 'fatura diverge' in a]

    def test_fotografia_contida_em_outra_mais_completa_nao_repete_aviso(self):
        self.gravar(fatura('antiga', 1001, ['a']), fatura('nova', 1502, ['a', 'b']))
        self.assertEqual(self.divergencias(), ['nova: fatura diverge 2 centavos'])

    def test_faturas_com_itens_proprios_ou_vazias_continuam_avisando(self):
        self.gravar(fatura('uma', 1001, ['a']), fatura('outra', 501, ['b']), fatura('vazia', 10, []))
        self.assertEqual(len(self.divergencias()), 3)

    def test_mesmos_itens_usam_a_leitura_mais_recente(self):
        self.gravar(fatura('antiga', 1001, ['a']), fatura('nova', 1003, ['a'], fonte='fala2'))
        self.assertEqual(self.divergencias(), ['nova: fatura diverge 3 centavos'])

    def test_fotografia_antiga_ainda_avisa_linhas_pendentes(self):
        self.gravar(fatura('antiga', 1001, ['a'], linhas_pendentes=2), fatura('nova', 1500, ['a', 'b']))
        self.assertTrue(any('2 linha(s)' in a for a in self.b.verificar()['avisos']))

    def test_aviso_conferido_sai_da_lista_e_volta_quando_o_valor_muda(self):
        self.gravar(fatura('f', 1502, ['a', 'b']))
        antes = consultar(self.b, '2027-01')
        aviso, = antes['avisos_base']
        self.assertIn('R$ 15,00', aviso['titulo'])
        pedido = dict(operacao='conferir_aviso', chave=aviso['chave'], impressao=aviso['impressao'])
        with self.assertRaisesRegex(ValueError, 'o que você conferiu'):
            preparar(self.b, pedido)
        self.salvar(**pedido, motivo='Centavos conferidos')
        depois = consultar(self.b, '2027-01')
        self.assertEqual(depois['avisos_base'], [])
        self.assertEqual(depois['avisos_conferidos'][0]['motivo'], 'Centavos conferidos')
        self.assertEqual(depois['analises'][0]['total_centavos'], antes['analises'][0]['total_centavos'])
        prova = self.b.verificar()
        self.assertTrue(prova['ok'])
        self.assertEqual(len(prova['avisos_conferidos']), 1)
        self.corrigir('f', total_centavos=1503)
        novo, = consultar(self.b, '2027-01')['avisos_base']
        with self.assertRaisesRegex(ValueError, 'O aviso mudou'):
            preparar(self.b, dict(pedido, motivo='Revisão antiga'))
        self.salvar(operacao='conferir_aviso', chave=novo['chave'], impressao=novo['impressao'], motivo='Conferido de novo')
        conferido, = consultar(self.b, '2027-01')['avisos_conferidos']
        self.assertEqual(conferido['versao'], 2)
        self.salvar(operacao='voltar_aviso', id=conferido['id'], versao=2)
        self.assertEqual(len(self.divergencias()), 1)

    def test_duplicacao_conferida_nao_esconde_uma_terceira_cobranca(self):
        self.gravar(cobranca('a2', 1000)); self.corrigir('a2', descricao='Compra a')
        aviso, = consultar(self.b, '2027-01')['avisos_base']
        self.salvar(operacao='conferir_aviso', chave=aviso['chave'], impressao=aviso['impressao'], motivo='Duas viagens')
        self.assertEqual(self.b.verificar()['avisos'], [])
        self.gravar(cobranca('a3', 1000)); self.corrigir('a3', descricao='Compra a')
        self.assertTrue(self.b.verificar()['avisos'])

    def test_pendencia_e_dado_incompleto_nao_podem_ser_so_conferidos(self):
        self.gravar({'id': 'p', 'tipo': 'pendencia', 'dados': {'descricao': 'Conferir titularidade', 'resolvida': False}},
                    cobranca('c', None))
        avisos = consultar(self.b, '2027-01')['avisos_base']
        self.assertEqual([a['impressao'] for a in avisos], [None, None])
        for a in avisos:
            with self.assertRaisesRegex(ValueError, 'registro for corrigido'):
                preparar(self.b, dict(operacao='conferir_aviso', chave=a['chave'], impressao=None, motivo='Tentativa'))

    def test_resolver_e_reabrir_pendencia(self):
        self.gravar({'id': 'p', 'tipo': 'pendencia', 'dados': {'descricao': 'Conferir titularidade', 'resolvida': False}})
        with self.assertRaisesRegex(ValueError, 'como a pendência foi resolvida'):
            preparar(self.b, dict(operacao='resolver_pendencia', id='p', versao=1))
        self.salvar(operacao='resolver_pendencia', id='p', versao=1, motivo='Titular confirmado')
        s = consultar(self.b, '2027-01')
        self.assertEqual((s['pendencias'], [p['id'] for p in s['pendencias_resolvidas']]), ([], ['p']))
        self.assertEqual(self.b.historico()[0]['motivo'], 'Titular confirmado')
        with self.assertRaisesRegex(ValueError, 'mudou'):
            preparar(self.b, dict(operacao='resolver_pendencia', id='p', versao=2, motivo='Repetido'))
        self.salvar(operacao='reabrir_pendencia', id='p', versao=2)
        self.assertEqual(len(self.b.verificar()['avisos']), 1)

    def test_conferencia_invalida_ou_repetida_e_rejeitada(self):
        dados = dict(chave='x', impressao='0' * 64, descricao='Aviso', data='2026-12-01', ativa=True, origens=ORIGEM)
        item = dict(id='c1', tipo='conferencia', dados=dados)
        for campo, valor in (('chave', ''), ('impressao', 'curta'), ('ativa', 1)):
            ruim = copy.deepcopy(item); ruim['dados'][campo] = valor
            with self.assertRaises(ValueError):
                self.b.preparar({'id': 'ruim', 'registros': [ruim]})
        with self.assertRaisesRegex(ValueError, 'já tem uma conferência'):
            self.b.preparar({'id': 'dupla', 'registros': [item, dict(item, id='c2')]})


if __name__ == '__main__':
    unittest.main()
