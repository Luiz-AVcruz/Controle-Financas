"""Prova da fronteira entre agenda, consulta desktop e totais financeiros."""
import copy
import tempfile
import unittest
from pathlib import Path
from app_bridge import consultar, preparar, aplicar
from nucleo import Base


class AgendaIntegracaoTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name);(p/'base').mkdir();self.b=Base(p/'base',p/'backups');self.b.iniciar()
        o=[{'fonte':'fonte','localizador':'Exemplo sintético'}]
        base={'professor':'Professor semanal','data':'2026-11-15','saldo_aulas':6,'precisao':'confirmado','origens':o,'contexto':'Saldo inicial de exemplo','total_aulas':10,'realizadas':4,'valor_pacote_centavos':48000,'categoria_id':'cat','origens_classificacao':o}
        self.b.aplicar({'id':'inicial','registros':[
            {'id':'fonte','tipo':'fonte','dados':{'natureza':'declaracao','data':'2026-11-15','texto':'Exemplo sintético de aulas'}},
            {'id':'cat','tipo':'categoria','dados':{'nome':'Aulas','ativa':True,'origens':o}},
            {'id':'prof','tipo':'aulas','dados':base},
            {'id':'agenda','tipo':'agenda_aulas','dados':{'aulas':'prof','inicio':'2026-11-16','dias_semana':[2],'pausas':[],'origens':o}}
        ]})
    def pedido(self,**kw):
        p={'aulas_id':'prof','versao':self.b.exportar()['registros']['prof']['versao'],'motivo':'Conferência sintética'};p.update(kw);return p
    def test_presenca_consistente_cli_desktop_sem_nova_despesa(self):
        d=consultar(self.b,'2026-11');s=d['aulas']['sessoes'][0]
        lote=preparar(self.b,self.pedido(operacao='registrar_aula',id_sessao=s['id'],versao_sessao=s['versao'],data=s['data'],data_original=s['data_original'],estado='realizada',extra=False))['lote']
        aplicar(self.b,lote)
        novo=consultar(self.b,'2026-11')
        self.assertEqual(novo['aulas']['professores'][0]['saldo_real'],5)
        self.assertEqual(self.b.aulas()['professores'][0]['saldo_aulas'],5)
        self.assertEqual(self.b.exportar()['registros']['prof']['dados']['saldo_aulas'],6)
        self.assertEqual(novo['analises'][0]['realizado_centavos'],0)
    def test_categoria_e_previsoes_estaveis_ao_navegar(self):
        a=consultar(self.b,'2026-11');b=consultar(self.b,'2027-01')
        aa=next(m for m in a['analises'] if m['mes']=='2027-01');bb=b['analises'][0]
        self.assertEqual(aa['total_centavos'],bb['total_centavos'])
        dezembro=next(m for m in a['analises'] if m['mes']=='2026-12')
        self.assertEqual(dezembro['composicao']['periodicos'],48000)
        self.assertEqual(dezembro['composicao']['mensalidades'],0)
        for m in a['analises']:
            self.assertEqual(sum(c['total_centavos'] for c in m['categorias']),m['total_centavos'])
            self.assertEqual(sum(m['composicao'].values()),m['total_centavos'])
        self.assertEqual(a['aulas']['professores'][0]['proximo_pagamento'],b['aulas']['professores'][0]['proximo_pagamento'])
    def test_mes_selecionado_independente_do_inicio_do_horizonte(self):
        anterior=consultar(self.b,'2026-11','2026-11')
        posterior=consultar(self.b,'2027-01','2026-11')
        self.assertEqual(posterior['mes_selecionado'],'2027-01')
        self.assertEqual(posterior['inicio_horizonte'],'2026-11')
        self.assertEqual(posterior['analises'],anterior['analises'])
        self.assertEqual(len(posterior['analises']),12)
        self.assertTrue(posterior['aulas']['sessoes'])
        self.assertTrue(all(s['data'].startswith('2027-01') for s in posterior['aulas']['sessoes']))
        with self.assertRaises(ValueError):
            consultar(self.b,'2026-10','2026-11')

    def test_excluir_extra_prevista_ou_realizada_recalcula_saldo_e_projecao(self):
        for estado in ('prevista','realizada'):
            nova=preparar(self.b,self.pedido(operacao='registrar_aula',data='2026-11-17',
                data_original='2026-11-17',estado=estado,extra=True))['lote']
            aplicar(self.b,nova)
            sid=next(x['id'] for x in nova['registros'] if x['tipo']=='sessao_aula')
            antes=consultar(self.b,'2026-11',mes_servicos='2026-11')['servicos']
            self.assertEqual(antes['professores'][0]['saldo_real'],5 if estado=='realizada' else 6)
            self.assertIn(sid,[s['id'] for s in antes['sessoes']])
            normal=next(s for s in antes['sessoes'] if not s['extra'])
            with self.assertRaises(ValueError):
                preparar(self.b,self.pedido(operacao='excluir_aula_extra',
                    id_sessao=normal['id'],versao_sessao=normal['versao']))
            excluir=preparar(self.b,self.pedido(operacao='excluir_aula_extra',
                id_sessao=sid,versao_sessao=1))['lote']
            aplicar(self.b,excluir)
            depois=consultar(self.b,'2026-11',mes_servicos='2026-11')['servicos']
            self.assertEqual(depois['professores'][0]['saldo_real'],6)
            self.assertNotIn(sid,[s['id'] for s in depois['sessoes']])
            self.assertTrue(self.b.exportar()['registros'][sid]['dados']['anulado'])
            self.assertNotEqual(depois['previsoes'],antes['previsoes'])

    def test_rotas_legadas_nao_perdem_creditos_ou_modificam_baseline(self):
        with self.assertRaises(ValueError):
            preparar(self.b,dict(operacao='editar',id='prof',versao=1,patch={'saldo_aulas':1},motivo='Não editar saldo inicial'))
        with self.assertRaises(ValueError):
            preparar(self.b,dict(operacao='registrar_previsao',id='prof',versao=1,data='2026-11-18',ocorrencia_mes='2026-11',valor_centavos=48000,pessoal_centavos=48000,meio='direto',motivo='Usar nova rota'))

if __name__=='__main__':unittest.main()
