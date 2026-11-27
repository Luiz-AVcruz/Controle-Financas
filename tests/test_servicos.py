"""Sessões e cobranças passam pela mesma base auditada do app."""
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app_bridge import aplicar, consultar, preparar
from nucleo import Base
from servicos import mes_padrao


class ServicosTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        raiz = Path(tmp.name)/'base'
        raiz.mkdir()
        self.base = Base(raiz, Path(tmp.name)/'backups')
        self.base.iniciar()

    def gravar(self, **pedido):
        lote = preparar(self.base, pedido)['lote']
        aplicar(self.base, lote)
        return {i['tipo']: i['id'] for i in lote['registros']}

    def criar_sessao(self, unidade='hora'):
        servico = self.gravar(operacao='salvar_servico', descricao='Sessão de exemplo',
                              unidade=unidade, tarifa_centavos=10001)['servico']
        sessao = self.gravar(operacao='salvar_sessao_servico', servico=servico,
                             data='2027-01-03', estado='prevista', minutos=90)['sessao_servico']
        return servico, sessao

    def test_previsao_horaria_substituida_por_cobranca_em_outro_mes(self):
        servico, sessao = self.criar_sessao()
        self.gravar(operacao='salvar_servico', id=servico, versao=1, descricao='Sessão de exemplo',
                    unidade='hora', tarifa_centavos=20000)
        antes = consultar(self.base, '2026-12', mes_servicos='2027-01')
        self.assertEqual(antes['servicos']['sessoes_servicos'][0]['valor_centavos'], 15002)
        self.assertEqual(antes['analises'][1]['previsto_centavos'], 15002)
        pedido = dict(operacao='cobrar_sessao_servico', id=sessao, versao=1,
                      data='2026-11-16', vencimento='2026-12-09', meio='cartao', valor_centavos=16500)
        p1 = preparar(self.base, pedido)['lote']
        p2 = preparar(self.base, pedido)['lote']
        aplicar(self.base, p1)
        with self.assertRaises(ValueError):
            aplicar(self.base, p2)
        with self.assertRaisesRegex(ValueError, 'Já existe cobrança'):
            preparar(self.base, dict(pedido, versao=2))
        depois = consultar(self.base, '2026-12', mes_servicos='2027-01')
        self.assertEqual(depois['analises'][0]['realizado_centavos'], 16500)
        self.assertEqual(depois['analises'][1]['previsto_centavos'], 0)
        self.assertEqual(depois['servicos']['sessoes_servicos'][0]['estado'], 'prevista')
        self.assertTrue(self.base.verificar()['integridade'])

    def test_vincular_existente_e_cancelar_preserva_cobranca(self):
        servico, sessao = self.criar_sessao('sessao')
        cid = self.gravar(operacao='criar_despesa', descricao='Sessão já lançada',
                          data='2026-11-16', meio='direto', valor_centavos=12345,
                          pessoal_centavos=12345)['cobranca']
        self.gravar(operacao='cobrar_sessao_servico', id=sessao, versao=1,
                    cobranca_id=cid, cobranca_versao=1)
        self.gravar(operacao='salvar_sessao_servico', id=sessao, versao=2, servico=servico,
                    data='2027-01-03', estado='nao_aconteceu')
        r = consultar(self.base, '2026-11', mes_servicos='2027-01')
        self.assertEqual(r['servicos']['sessoes_servicos'][0]['cobranca_id'], cid)
        self.assertEqual(r['analises'][0]['realizado_centavos'], 12345)
        self.assertEqual(r['analises'][2]['previsto_centavos'], 0)
        self.assertEqual([k for k,x in r['registros'].items() if x['tipo']=='cobranca'], [cid])

    def test_mes_inicial_usa_proxima_sessao_com_pausa_e_exclusoes(self):
        self.assertEqual(mes_padrao({}, date(2026,11,30)), '2026-11')
        servico, sessao = self.criar_sessao()
        self.assertEqual(mes_padrao(self.base.exportar()['registros'], date(2026,12,31)), '2027-01')
        self.gravar(operacao='salvar_sessao_servico', id=sessao, versao=1, servico=servico,
                    data='2027-01-03', estado='nao_aconteceu', minutos=90)
        self.assertEqual(mes_padrao(self.base.exportar()['registros'], date(2026,12,31)), '2026-12')
        calendario = {
            'prof': {'tipo':'aulas','dados':{}},
            'agenda': {'tipo':'agenda_aulas','dados':{'aulas':'prof','inicio':'2026-11-16',
                       'dias_semana':[0], 'pausas':[{'inicio':'2026-11-30','fim':'2026-11-30'}]}},
            'extra': {'tipo':'sessao_aula','dados':{'aulas':'prof','data':'2026-11-30',
                      'data_original':'2026-11-30','extra':True,'anulado':True,'estado':'prevista'}}
        }
        self.assertEqual(mes_padrao(calendario,date(2026,11,23)), '2026-11')
        self.assertEqual(mes_padrao(calendario,date(2026,11,30)), '2026-12')
