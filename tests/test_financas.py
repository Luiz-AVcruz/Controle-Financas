import copy
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from nucleo import Base, restaurar, hashfile


class FinanceiroTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base_dir = Path(self.tmp.name) / 'base'
        self.backups = Path(self.tmp.name) / 'backups'
        self.base_dir.mkdir(mode=0o700)
        self.b = Base(self.base_dir, self.backups)
        self.b.iniciar()

    @staticmethod
    def item(id_, tipo, dados, **extra):
        dados = copy.deepcopy(dados)
        if tipo in ('cobranca', 'ajuste', 'compra', 'compromisso'):
            monetary = dados.get('valor_centavos')
            if 'pessoal_centavos' not in dados:
                if tipo == 'compromisso':
                    dados['pessoal_centavos'] = None
                elif dados.get('moeda') == 'BRL' and type(monetary) is int:
                    dados['pessoal_centavos'] = monetary
                else:
                    dados['pessoal_centavos'] = None
            if tipo == 'compra':
                for installment in dados.get('cronograma', []):
                    if 'pessoal_centavos' not in installment:
                        installment['pessoal_centavos'] = installment.get('valor_centavos') if dados.get('moeda') == 'BRL' else None
            if tipo == 'compromisso':
                for phase in dados.get('fases', []):
                    if 'pessoal_centavos' not in phase:
                        phase['pessoal_centavos'] = phase.get('valor_centavos') if phase.get('moeda') == 'BRL' else None
            child_known = any(c.get('pessoal_centavos') is not None for c in dados.get('cronograma', [])) or any(
                f.get('pessoal_centavos') is not None for f in dados.get('fases', []))
            if dados.get('pessoal_centavos') is not None or child_known:
                dados.setdefault('contexto', 'Parte pessoal explicitamente assumida neste fixture.')
                dados.setdefault('origens_contexto', copy.deepcopy(dados.get('origens', [])))
        return {'id': id_, 'tipo': tipo, 'dados': dados, **extra}

    def lote(self, id_, *registros):
        return {'id': id_, 'registros': list(registros)}

    def declaracao(self, id_='fonte', texto='Informado pelo usuário'):
        return self.item(id_, 'fonte', {'natureza': 'declaracao', 'data': '2026-11-01', 'texto': texto})

    @staticmethod
    def origem(fonte='fonte', localizador='conversa'):
        return [{'fonte': fonte, 'localizador': localizador}]

    def cobranca(self, id_, valor=1000, *, data='2026-11-10', vencimento=None,
                 moeda='BRL', evidencia='informada', descricao='Curso', **extra):
        x = {'descricao': descricao, 'data': data, 'meio': 'direto' if vencimento is None else 'cartao',
             'valor_centavos': valor, 'moeda': moeda, 'origens': self.origem(), 'evidencia': evidencia}
        if vencimento is not None:
            x['vencimento'] = vencimento
        x.update(extra)
        return self.item(id_, 'cobranca', x)

    def compra_para_estorno(self):
        return self.item('compra', 'compra', {
            'descricao': 'Curso em três parcelas', 'data': '2026-11-05', 'valor_centavos': 30000,
            'moeda': 'BRL', 'origens': self.origem(), 'categoria_id': 'educacao',
            'origens_classificacao': self.origem(),
            'cronograma': [{'data': d, 'valor_centavos': 10000}
                           for d in ('2026-11-09', '2026-12-09', '2027-01-09')]})

    def estorno_da_compra(self, valor, **extra):
        return self.item('estorno', 'ajuste', {
            'descricao': 'Crédito do curso', 'data': '2026-11-08', 'vencimento': '2026-11-09',
            'meio': 'cartao', 'valor_centavos': -valor, 'moeda': 'BRL', 'origens': self.origem(),
            'evidencia': 'informada', 'natureza': 'estorno', 'compra': 'compra', **extra})

    def test_credito_integral_unico_preserva_parcelas_e_concilia_fontes(self):
        from app_bridge import consultar
        cat = self.item('educacao', 'categoria', {'nome': 'Educação', 'ativa': True, 'origens': self.origem()})
        credito = self.estorno_da_compra(30000)
        self.b.aplicar(self.lote('pluggy', self.declaracao(), cat, self.compra_para_estorno(),
            self.cobranca('p1', 10000, data='2026-11-05', vencimento='2026-11-09', compra='compra', parcela=1), credito))
        antes = consultar(self.b, '2026-11')
        self.assertEqual([m['total_conhecido_centavos'] for m in antes['meses'][:3]], [-20000, 0, 0])
        self.assertEqual([m['previsao_pessoal_centavos'] for m in antes['meses'][:3]], [0, 10000, 10000])
        self.assertEqual(antes['resumos_compras']['compra']['pessoal']['liquido_previsto_centavos'], 0)

        # O OFX acrescenta evidência à linha existente e a usa como componente da fatura.
        novo_credito = copy.deepcopy(credito)
        novo_credito.update(versao_esperada=1, motivo='Confirmado no OFX')
        novo_credito['dados']['origens'] += self.origem('ofx', 'Crédito documentado na fatura')
        fatura = self.item('fatura', 'fatura', {
            'descricao': 'Fatura de novembro', 'vencimento': '2026-11-09', 'total_centavos': -20000,
            'origens': self.origem('ofx'), 'componentes': [{'registro': 'p1'}, {'registro': 'estorno'}]})
        self.b.aplicar(self.lote('ofx', self.declaracao('ofx'), novo_credito, fatura,
            self.cobranca('p2', 10000, data='2026-12-05', vencimento='2026-12-09', compra='compra', parcela=2),
            self.cobranca('p3', 10000, data='2027-01-05', vencimento='2027-01-09', compra='compra', parcela=3)))
        depois = consultar(self.b, '2026-11')
        self.assertEqual([m['total_conhecido_centavos'] for m in depois['meses'][:3]], [-20000, 10000, 10000])
        ajustes = [i for i in depois['analises'][0]['itens'] if i['tipo_movimento']=='estorno']
        self.assertEqual([(i['categoria_id'], i['pessoal_centavos']) for i in ajustes], [('educacao', -30000)])
        resumo = depois['resumos_compras']['compra']['pessoal']
        self.assertEqual([resumo[k]['centavos'] for k in ('cobrado','estornos','restante')], [30000,-30000,0])
        self.assertEqual(resumo['liquido_previsto_centavos'], 0)
        self.assertTrue(self.b.verificar()['integridade'])

    def test_cancelamento_preserva_cronograma_e_cobranca_real_prevalece(self):
        from app_bridge import consultar
        compra = self.compra_para_estorno()
        compra['dados'].pop('categoria_id')
        compra['dados']['cronograma'][1]['origens_cancelamento'] = []
        lote = self.lote('canceladas', self.declaracao(), compra,
            self.cobranca('p1', 10000, data='2026-11-05', vencimento='2026-11-09', compra='compra', parcela=1))
        with self.assertRaisesRegex(ValueError, 'origens_cancelamento'):
            self.b.preparar(lote)
        for parcela in compra['dados']['cronograma'][1:]:
            parcela['origens_cancelamento'] = self.origem(localizador='Confirmação de cancelamento')
        self.b.aplicar(lote)
        self.assertEqual(self.b.mes('2026-11')['parcelas_futuras'], [])
        self.assertEqual(self.b.mes('2026-11')['total_conhecido_centavos'], 10000)
        self.b.aplicar(self.lote('credito-parcial', self.estorno_da_compra(4000, pessoal_centavos=None),
            self.cobranca('p2', 10000, data='2026-12-05', vencimento='2026-12-09', compra='compra', parcela=2)))
        app = consultar(self.b, '2026-11')
        self.assertEqual([m['total_conhecido_centavos'] for m in app['meses'][:3]], [10000, 10000, 0])
        self.assertEqual([i['id_registro'] for i in app['analises'][0]['fora_total']], ['estorno'])
        resumo = app['resumos_compras']['compra']
        self.assertEqual([p['estado'] for p in resumo['parcelas']], ['lancada','lancada','cancelada'])
        self.assertEqual(resumo['integral']['liquido_previsto_centavos'], 16000)
        self.assertIsNone(resumo['pessoal']['liquido_previsto_centavos'])
        self.assertTrue(any('parcela cobrada após' in a for a in self.b.verificar()['avisos']))

    def test_previsao_pessoal_conhecida_ainda_nao_cobrada_impede_completude(self):
        assinatura = self.item('assinatura', 'compromisso', {
            'descricao': 'Assinatura pessoal conhecida', 'inicio': '2026-11-01',
            'periodicidade_meses': 1, 'fases': [{'desde': '2026-11-01', 'valor_centavos': 2000, 'moeda': 'BRL'}],
            'origens': self.origem()})
        cobertura = self.item('cobertura', 'cobertura', {'mes': '2026-11', 'completa': True, 'observacao': 'Fonte apresentada'})
        self.b.aplicar(self.lote('nao-cobrada', self.declaracao(), assinatura, cobertura))
        r = self.b.mes('2026-11')
        self.assertEqual(r['total_conhecido_centavos'], 0)
        self.assertTrue(any(p['pessoal_centavos'] == 2000 and p['data']=='2026-11-01' for p in r['previsoes_mes_e_tres_seguintes']))
        self.assertFalse(r['levantamento_completo_declarado'])

    def test_compromisso_parcial_raiz_e_fase_posterior_override(self):
        assinatura = self.item('shared', 'compromisso', {
            'descricao': 'Serviço compartilhado', 'inicio': '2026-11-01',
            'periodicidade_meses': 1, 'pessoal_centavos': 5000,
            'fases': [{'desde': '2026-11-01', 'valor_centavos': 10000, 'moeda': 'BRL', 'pessoal_centavos': None},
                      {'desde': '2026-12-01', 'valor_centavos': 12000, 'moeda': 'BRL', 'pessoal_centavos': 6000}],
            'origens': self.origem()})
        self.b.aplicar(self.lote('partial-service', self.declaracao(), assinatura))
        r=self.b.mes('2026-11')
        previsoes={p['data']:p['pessoal_centavos'] for p in r['previsoes_mes_e_tres_seguintes']}
        self.assertEqual(previsoes['2026-11-01'],5000)
        self.assertEqual(previsoes['2026-12-01'],6000)
        self.assertEqual(r['recorrentes_referencia_fim_do_mes'][0]['equivalente_mensal_centavos'],5000)

    def test_parcelas_pessoais_parciais_nao_podem_exceder_total_pessoal(self):
        compra = self.item('shared-buy', 'compra', {
            'descricao': 'Compra compartilhada', 'data': '2026-11-01', 'valor_centavos':10000,
            'moeda':'BRL', 'pessoal_centavos':5000,
            'cronograma':[{'data':'2026-11-01','valor_centavos':6000,'pessoal_centavos':6000},
                          {'data':'2026-12-01','valor_centavos':4000,'pessoal_centavos':None}],
            'origens':self.origem()})
        with self.assertRaises(ValueError): self.b.preparar(self.lote('impossible-partial',self.declaracao(),compra))

    def test_resumo_nao_lista_terceiro_como_gasto_pessoal(self):
        from apresentacao import resumo
        self.b.aplicar(self.lote('somente-terceiro',self.declaracao(),self.cobranca('supermercado',valor=30000,pessoal_centavos=0,descricao='Supermercado por conta de terceiros')))
        texto=resumo(self.b.mes('2026-11'))
        pessoais=texto.split('## Seus gastos identificados')[1].split('## Responsabilidade pessoal a apurar')[0]
        terceiros=texto.split('## Valores atribuídos a terceiros')[1].split('## Custo recorrente de referência')[0]
        self.assertNotIn('Supermercado por conta de terceiros',pessoais)
        self.assertIn('Supermercado por conta de terceiros',terceiros)

    def test_sem_registros_indica_levantamento_incompleto(self):
        self.assertEqual(self.b.mes('2026-11')['total_conhecido_centavos'], 0)
        self.assertFalse(self.b.mes('2026-11')['levantamento_completo_declarado'])

    def test_idempotencia_do_lote_e_id_reutilizado_com_conteudo_diferente(self):
        batch = self.lote('lote-1', self.declaracao(), self.cobranca('c1'))
        self.assertTrue(self.b.preparar(batch)['valido'])
        self.b.aplicar(batch)
        antes = self.b.exportar()
        self.assertFalse(self.b.aplicar(copy.deepcopy(batch))['reaplicado'])
        self.assertEqual(antes, self.b.exportar())
        conflito = self.lote('lote-1', self.declaracao(texto='alterado'))
        with self.assertRaises(ValueError):
            self.b.aplicar(conflito)

    def test_documento_repetido_no_lote_e_rejeitado_sem_duplicar_arquivo(self):
        doc = Path(self.tmp.name) / 'fatura.txt'
        doc.write_text('Fatura: R$ 10,00')
        src1 = self.item('s1', 'fonte', {'natureza': 'documento', 'data': '2026-11-01', 'arquivo': doc.name, 'sha256': hashfile(doc)})
        src2 = self.item('s2', 'fonte', {'natureza': 'documento', 'data': '2026-11-02', 'arquivo': doc.name, 'sha256': hashfile(doc)})
        batch = self.lote('docs', src1, src2)
        with self.assertRaises(ValueError):
            self.b.preparar(batch, doc.parent)
        self.assertEqual(self.b.exportar()['registros'], {})

    def test_compras_legitimas_iguais_nao_sao_mescladas(self):
        c1 = self.cobranca('c1', descricao='Mesmo curso')
        c2 = self.cobranca('c2', descricao='Mesmo curso')
        self.b.aplicar(self.lote('iguais', self.declaracao(), c1, c2))
        report = self.b.mes('2026-11')
        self.assertEqual(report['gastos_brutos_centavos'], 2000)
        self.assertTrue(any('Possível duplicação' in s for s in report['avisos']))

    def test_parcelas_em_meses_diferentes_nao_recontam_compra_integral(self):
        compra = self.item('compra', 'compra', {
            'descricao': 'Equipamento curso', 'data': '2026-11-10', 'valor_centavos': 3000,
            'moeda': 'BRL', 'cronograma': [
                {'data': '2026-11-10', 'valor_centavos': 1000},
                {'data': '2026-12-10', 'valor_centavos': 1000},
                {'data': '2027-01-10', 'valor_centavos': 1000}], 'origens': self.origem()})
        c1 = self.item('p1', 'cobranca', {**self.cobranca('tmp', 1000, vencimento='2026-12-05', data='2026-11-10')['dados'], 'compra': 'compra', 'parcela': 1})
        c2 = self.item('p2', 'cobranca', {**self.cobranca('tmp', 1000, vencimento='2027-01-05', data='2026-12-10')['dados'], 'compra': 'compra', 'parcela': 2})
        self.b.aplicar(self.lote('parcelas', self.declaracao(), compra, c1, c2))
        nov = self.b.mes('2026-12')
        self.assertEqual(nov['total_conhecido_centavos'], 1000)
        self.assertEqual([(x['data'], x['valor_centavos']) for x in nov['previsoes_mes_e_tres_seguintes']], [('2027-01-10', 1000)])
        jan = self.b.mes('2027-01')
        self.assertEqual(jan['total_conhecido_centavos'], 1000)
        self.assertEqual([(x['data'], x['parcela']) for x in jan['previsoes_mes_e_tres_seguintes']], [('2027-01-10', 3)])

    def test_anual_reajuste_cancelamento_preservam_historico_e_previsoes(self):
        commitment = self.item('anual', 'compromisso', {
            'descricao': 'Curso anual', 'inicio': '2025-11-15', 'periodicidade_meses': 12,
            'fim': '2027-11-15', 'fases': [
                {'desde': '2025-11-15', 'valor_centavos': 12000, 'moeda': 'BRL'},
                {'desde': '2026-11-15', 'valor_centavos': 18000, 'moeda': 'BRL'}], 'origens': self.origem()})
        self.b.aplicar(self.lote('annual', self.declaracao(), commitment))
        r = self.b.mes('2026-11')
        self.assertEqual(r['recorrentes_referencia_fim_do_mes'][0]['equivalente_mensal_centavos'], 1500)
        self.assertEqual([(p['data'], p['valor_centavos']) for p in r['previsoes_mes_e_tres_seguintes']], [('2026-11-15', 18000)])
        # Register actual charge; it replaces this occurrence in projections only.
        charge = self.item('annual-charge', 'cobranca', {**self.cobranca('tmp', 18000, data='2026-11-15')['dados'], 'compromisso': 'anual', 'ocorrencia': '2026-11-15'})
        self.b.aplicar(self.lote('annual-charge-lot', charge))
        r = self.b.mes('2026-11')
        self.assertEqual(r['total_conhecido_centavos'], 18000)
        self.assertEqual(r['previsoes_mes_e_tres_seguintes'], [])

    def test_cobrancas_vinculadas_com_valor_ou_data_divergentes_alertam_sem_reescrever_valores(self):
        purchase = self.item('purchase', 'compra', {
            'descricao': 'Curso em parcelas', 'data': '2026-11-10', 'valor_centavos': 1000,
            'moeda': 'BRL', 'cronograma': [{'data': '2026-11-10', 'valor_centavos': 1000}],
            'origens': self.origem()})
        commitment = self.item('commitment', 'compromisso', {
            'descricao': 'Assinatura', 'inicio': '2026-11-10', 'periodicidade_meses': 1,
            'fases': [{'desde': '2026-11-10', 'valor_centavos': 2000, 'moeda': 'BRL'}],
            'origens': self.origem()})
        parcel = self.item('parcel-charge', 'cobranca', {
            **self.cobranca('tmp', 1100, data='2026-11-12')['dados'], 'compra': 'purchase', 'parcela': 1})
        recurring = self.item('recurring-charge', 'cobranca', {
            **self.cobranca('tmp', 2200, data='2026-11-11')['dados'],
            'compromisso': 'commitment', 'ocorrencia': '2026-11-10'})
        result = self.b.aplicar(self.lote('divergent-sources', self.declaracao(), purchase, commitment, parcel, recurring))
        self.assertTrue(any('parcel-charge: valor/moeda diverge' in message for message in result['avisos']))
        self.assertTrue(any('parcel-charge: data diverge' in message for message in result['avisos']))
        self.assertTrue(any('recurring-charge: valor/moeda diverge' in message for message in result['avisos']))
        self.assertTrue(any('recurring-charge: data diverge' in message for message in result['avisos']))
        report = self.b.mes('2026-11')
        self.assertEqual(report['gastos_brutos_centavos'], 3300)
        self.assertEqual(self.b.exportar()['registros']['parcel-charge']['dados']['valor_centavos'], 1100)
        self.assertEqual(self.b.exportar()['registros']['recurring-charge']['dados']['valor_centavos'], 2200)

    def test_cobranca_futura_conhecida_substitui_previsao_da_ocorrencia(self):
        commitment = self.item('monthly', 'compromisso', {
            'descricao': 'Assinatura', 'inicio': '2026-11-15', 'periodicidade_meses': 1,
            'fases': [{'desde': '2026-11-15', 'valor_centavos': 1200, 'moeda': 'BRL'}],
            'origens': self.origem()})
        future = self.item('dec-charge', 'cobranca', {
            **self.cobranca('tmp', 1200, data='2026-12-15')['dados'],
            'compromisso': 'monthly', 'ocorrencia': '2026-12-15'})
        self.b.aplicar(self.lote('known-future', self.declaracao(), commitment, future))
        report = self.b.mes('2026-11')
        self.assertEqual([x['id'] for x in report['cobrancas_futuras']], ['dec-charge'])
        self.assertFalse(any(x['origem']=='monthly' and x['data']=='2026-12-15' for x in report['previsoes_mes_e_tres_seguintes']))

    def test_anular_ocorrencia_de_dezembro_permite_fim_exclusivo_no_inicio_de_dezembro(self):
        commitment = self.item('monthly', 'compromisso', {
            'descricao': 'Assinatura', 'inicio': '2026-11-01', 'periodicidade_meses': 1,
            'fases': [{'desde': '2026-11-01', 'valor_centavos': 1200, 'moeda': 'BRL'}],
            'origens': self.origem()})
        charge = self.item('dec-charge', 'cobranca', {
            **self.cobranca('tmp', 1200, data='2026-12-01')['dados'],
            'compromisso': 'monthly', 'ocorrencia': '2026-12-01'})
        self.b.aplicar(self.lote('pre-cancellation', self.declaracao(), commitment, charge))
        state = self.b.exportar()['registros']
        shorten = self.item('monthly', 'compromisso', {
            **state['monthly']['dados'], 'fim': '2026-12-01'}, versao_esperada=1, motivo='Assinatura encerrada antes da cobrança de dezembro')
        with self.assertRaisesRegex(ValueError, 'Ocorrência fora do compromisso'):
            self.b.preparar(self.lote('shorten-only', shorten))
        annul = self.item('dec-charge', 'cobranca', {
            **state['dec-charge']['dados'], 'anulado': True}, versao_esperada=1, motivo='Cobrança não deveria ter ocorrido')
        self.b.aplicar(self.lote('cancel-and-shorten', annul, shorten))
        report = self.b.mes('2026-12')
        self.assertEqual(report['total_conhecido_centavos'], 0)
        self.assertFalse(any(x['origem']=='monthly' and x['data']=='2026-12-01' for x in report['previsoes_mes_e_tres_seguintes']))
        self.assertTrue(self.b.verificar()['ok'])

    def test_anulacao_de_cobranca_preserva_auditoria_restaura_previsao_e_exige_anular_ajustes(self):
        purchase = self.item('purchase', 'compra', {
            'descricao': 'Curso parcelado', 'data': '2026-11-10', 'valor_centavos': 1000,
            'moeda': 'BRL', 'cronograma': [{'data': '2026-11-10', 'valor_centavos': 1000}],
            'origens': self.origem()})
        charge = self.item('charge', 'cobranca', {
            **self.cobranca('tmp', 1000, data='2026-11-10')['dados'], 'compra': 'purchase', 'parcela': 1})
        adjustment = self.item('adjustment', 'ajuste', {
            'descricao': 'Estorno parcial', 'data': '2026-11-12', 'meio': 'direto', 'valor_centavos': -200,
            'moeda': 'BRL', 'origens': self.origem(), 'evidencia': 'informada', 'cobranca': 'charge',
            'natureza': 'estorno'})
        self.b.aplicar(self.lote('initial', self.declaracao(), purchase, charge, adjustment))
        self.assertEqual(self.b.mes('2026-11')['total_conhecido_centavos'], 800)
        before = self.b.exportar()
        annul_charge = self.item('charge', 'cobranca', {**before['registros']['charge']['dados'], 'anulado': True},
                                 versao_esperada=1, motivo='Lançamento não pertence à compra')
        annul_adjustment = self.item('adjustment', 'ajuste', {**before['registros']['adjustment']['dados'], 'anulado': True},
                                     versao_esperada=1, motivo='Estorno associado ao lançamento incorreto')
        with self.assertRaisesRegex(ValueError, 'referência ativa a registro anulado'):
            self.b.preparar(self.lote('partial-annul', annul_charge))
        self.assertEqual(before, self.b.exportar())
        self.b.aplicar(self.lote('annul-both', annul_charge, annul_adjustment))
        after = self.b.exportar()
        self.assertEqual(after['registros']['charge']['versao'], 2)
        self.assertEqual(after['registros']['adjustment']['versao'], 2)
        self.assertEqual(len(after['auditoria']), len(before['auditoria']) + 2)
        self.assertTrue(self.b.verificar()['ok'])
        report = self.b.mes('2026-11')
        self.assertEqual(report['total_conhecido_centavos'], 0)
        self.assertEqual([(x['origem'], x['parcela'], x['valor_centavos'])
                          for x in report['previsoes_mes_e_tres_seguintes']], [('purchase', 1, 1000)])

    def test_estornos_e_pagamento_de_fatura_nao_criam_nova_despesa(self):
        charge = self.cobranca('c1', 5000, vencimento='2026-11-20', data='2026-11-01')
        refund = self.item('refund', 'ajuste', {
            'descricao': 'Estorno parcial', 'data': '2026-11-12', 'meio': 'cartao', 'vencimento': '2026-11-20',
            'valor_centavos': -1000, 'moeda': 'BRL', 'origens': self.origem(), 'evidencia': 'informada',
            'cobranca': 'c1', 'natureza': 'estorno'})
        invoice = self.item('invoice', 'fatura', {
            'descricao': 'Fatura novembro', 'vencimento': '2026-11-20', 'total_centavos': 4000,
            'componentes': [{'registro': 'c1'}, {'registro': 'refund'}], 'origens': self.origem()})
        payment = self.item('payment', 'pagamento', {
            'descricao': 'Pagamento fatura', 'data': '2026-11-22', 'valor_centavos': 4000,
            'moeda': 'BRL', 'origens': self.origem(), 'fatura': 'invoice'})
        self.b.aplicar(self.lote('invoice-lot', self.declaracao(), charge, refund, invoice, payment))
        r = self.b.mes('2026-11')
        self.assertEqual(r['gastos_brutos_centavos'], 5000)
        self.assertEqual(r['ajustes_centavos'], -1000)
        self.assertEqual(r['total_conhecido_centavos'], 4000)
        self.assertEqual(len(r['cobrancas']), 1)

    def test_cobranca_real_substitui_previsao_e_desconhecidos_ficam_fora_do_total(self):
        commitment = self.item('monthly', 'compromisso', {
            'descricao': 'Assinatura', 'inicio': '2026-11-01', 'periodicidade_meses': 1,
            'fases': [{'desde': '2026-11-01', 'valor_centavos': 999, 'moeda': 'BRL'}], 'origens': self.origem()})
        unknown = self.cobranca('unknown', None, data='2026-11-02', moeda='USD', evidencia='pendente', descricao='Compra USD')
        self.b.aplicar(self.lote('mixed', self.declaracao(), commitment, unknown))
        r = self.b.mes('2026-11')
        self.assertEqual(r['total_conhecido_centavos'], 0)
        self.assertEqual(len(r['fora_do_total']), 1)
        # The unknown November charge does not prove that the recurring November occurrence happened.
        self.assertEqual(len(r['previsoes_mes_e_tres_seguintes']), 4)

    def test_valor_original_estrangeiro_nao_substitui_valor_cobrado_em_reais(self):
        charge = self.cobranca('fx', 1777, moeda='BRL', valor_original={'moeda': 'USD', 'valor_centavos': 999})
        self.b.aplicar(self.lote('fx-lot', self.declaracao(), charge))
        report = self.b.mes('2026-11')
        self.assertEqual(report['total_conhecido_centavos'], 1777)
        self.assertEqual(report['cobrancas'][0]['valor_original'], {'moeda': 'USD', 'valor_centavos': 999})

    def test_total_bruto_30000_com_responsabilidade_pessoal_zero_e_de_terceiros(self):
        purchase = self.item('purchase', 'compra', {
            'descricao': 'Compra para terceiro', 'data': '2026-11-10', 'valor_centavos': 30000,
            'pessoal_centavos': 0, 'moeda': 'BRL',
            'cronograma': [{'data': '2026-11-10', 'valor_centavos': 30000, 'pessoal_centavos': 0}],
            'origens': self.origem(), 'contexto': 'Compra integralmente para terceiro'})
        charge = self.item('charge', 'cobranca', {
            **self.cobranca('tmp', 30000)['dados'], 'compra': 'purchase', 'parcela': 1,
            'pessoal_centavos': 0, 'contexto': 'Compra integralmente para terceiro'})
        self.b.aplicar(self.lote('third-party', self.declaracao(), purchase, charge))
        report = self.b.mes('2026-11')
        self.assertEqual(report['versao_relatorio'], 2)
        self.assertEqual(report['total_conhecido_centavos'], 0)
        self.assertEqual(report['gastos_brutos_integral_centavos'], 30000)
        self.assertEqual(report['total_integral_centavos'], 30000)
        self.assertEqual(report['terceiros_centavos'], 30000)

    def test_parte_pessoal_parcial_separa_integral_e_terceiros(self):
        charge = self.cobranca('mixed', 10000, pessoal_centavos=3000, contexto='70 por cento é de terceiros')
        self.b.aplicar(self.lote('partial-share', self.declaracao(), charge))
        report = self.b.mes('2026-11')
        self.assertEqual(report['total_conhecido_centavos'], 3000)
        self.assertEqual(report['gastos_brutos_integral_centavos'], 10000)
        self.assertEqual(report['terceiros_centavos'], 7000)

    def test_responsabilidade_desconhecida_fica_visivel_fora_dos_totais_e_impede_completude(self):
        charge = self.cobranca('unknown-share', 10000, pessoal_centavos=None)
        coverage = self.item('coverage', 'cobertura', {'mes': '2026-11', 'completa': True, 'observacao': 'Extrato conferido'})
        self.b.aplicar(self.lote('unknown-share-lot', self.declaracao(), charge, coverage))
        report = self.b.mes('2026-11')
        self.assertEqual(report['total_conhecido_centavos'], 0)
        self.assertEqual(report['total_integral_centavos'], 10000)
        self.assertEqual(report['terceiros_centavos'], 0)
        self.assertEqual(len(report['pessoal_indefinido']), 1)
        self.assertEqual(report['pessoal_indefinido'][0]['id'], 'unknown-share')
        self.assertFalse(report['levantamento_completo_declarado'])
        self.assertTrue(any('responsabilidade pessoal desconhecida' in warning for warning in report['avisos']))

    def test_estorno_sem_vinculo_nao_cria_receita_ou_total_a_receber(self):
        refund = self.item('refund', 'ajuste', {
            'descricao': 'Estorno sem compra identificada', 'data': '2026-11-12', 'meio': 'direto',
            'valor_centavos': -5000, 'pessoal_centavos': None, 'moeda': 'BRL',
            'origens': self.origem(), 'evidencia': 'informada', 'natureza': 'estorno'})
        self.b.aplicar(self.lote('unlinked-refund', self.declaracao(), refund))
        report = self.b.mes('2026-11')
        self.assertEqual(report['total_conhecido_centavos'], 0)
        self.assertEqual(report['total_integral_centavos'], -5000)
        self.assertEqual(report['pessoal_indefinido'][0]['id'], 'refund')
        self.assertTrue(any('sem cobrança vinculada' in warning for warning in report['avisos']))
        self.assertNotIn('receitas', report)
        self.assertNotIn('a_receber_centavos', report)

    def test_fatura_reconcilia_valor_integral_quando_parte_pessoal_e_zero(self):
        charge = self.item('charge', 'cobranca', {
            **self.cobranca('tmp', 30000, vencimento='2026-11-20')['dados'],
            'pessoal_centavos': 0, 'contexto': 'Compra paga integralmente por terceiro'})
        invoice = self.item('invoice', 'fatura', {
            'descricao': 'Fatura', 'vencimento': '2026-11-20', 'total_centavos': 30000,
            'componentes': [{'registro': 'charge'}], 'origens': self.origem()})
        self.b.aplicar(self.lote('zero-personal-invoice', self.declaracao(), charge, invoice))
        report = self.b.mes('2026-11')
        self.assertEqual(report['gastos_brutos_integral_centavos'], 30000)
        self.assertEqual(report['total_conhecido_centavos'], 0)
        self.assertFalse(any('fatura diverge' in warning for warning in report['avisos']))

    def test_previsoes_mostram_parcela_pessoal_sem_altera_total_real_do_mes(self):
        purchase = self.item('future-purchase', 'compra', {
            'descricao': 'Curso futuro', 'data': '2026-12-10', 'valor_centavos': 10000,
            'pessoal_centavos': 3000, 'moeda': 'BRL',
            'cronograma': [{'data': '2026-12-10', 'valor_centavos': 10000, 'pessoal_centavos': 3000}],
            'origens': self.origem(), 'contexto': 'Parte pessoal conforme declaração'})
        self.b.aplicar(self.lote('future-only', self.declaracao(), purchase))
        report = self.b.mes('2026-11')
        self.assertEqual(report['total_conhecido_centavos'], 0)
        predicted = next(x for x in report['previsoes_mes_e_tres_seguintes'] if x['origem']=='future-purchase')
        self.assertEqual(predicted['valor_integral_centavos'], 10000)
        self.assertEqual(predicted['pessoal_centavos'], 3000)
        self.assertEqual(predicted['terceiros_centavos'], 7000)

    def test_compra_com_total_desconhecido_nao_herda_parcelas_como_pessoais(self):
        purchase = self.item('partial-import', 'compra', {
            'descricao': 'Compra parcelada ainda não apurada', 'data': '2026-11-10',
            'valor_centavos': None, 'pessoal_centavos': None, 'moeda': 'BRL',
            'cronograma': [{'data': '2026-11-10', 'valor_centavos': 10000, 'pessoal_centavos': None}],
            'origens': self.origem()})
        coverage = self.item('coverage', 'cobertura', {'mes': '2026-11', 'completa': True, 'observacao': 'Fatura consultada'})
        self.b.aplicar(self.lote('partial-import', self.declaracao(), purchase, coverage))
        report = self.b.mes('2026-11')
        predicted = report['previsoes_mes_e_tres_seguintes'][0]
        self.assertEqual(predicted['valor_integral_centavos'], 10000)
        self.assertIsNone(predicted['pessoal_centavos'])
        self.assertIsNone(predicted['terceiros_centavos'])
        self.assertEqual(report['total_conhecido_centavos'], 0)
        self.assertFalse(report['levantamento_completo_declarado'])

    def test_compra_total_desconhecido_pode_ter_parcela_futura_pessoal_confirmada(self):
        purchase = self.item('known-installment', 'compra', {
            'descricao': 'Curso confirmado pelo titular', 'data': '2026-11-10',
            'valor_centavos': None, 'pessoal_centavos': None, 'moeda': 'BRL',
            'cronograma': [{'data': '2026-11-10', 'valor_centavos': 10000, 'pessoal_centavos': 10000}],
            'origens': self.origem(), 'contexto': 'O titular confirma esta parcela como sua',
            'origens_contexto': self.origem()})
        self.b.aplicar(self.lote('known-installment', self.declaracao(), purchase))
        report = self.b.mes('2026-11')
        predicted = report['previsoes_mes_e_tres_seguintes'][0]
        self.assertEqual(predicted['valor_integral_centavos'], 10000)
        self.assertEqual(predicted['pessoal_centavos'], 10000)

    def test_resumo_markdown_destaca_pessoal_e_indefinido(self):
        from apresentacao import resumo
        charge = self.cobranca('unknown', 10000, pessoal_centavos=None)
        self.b.aplicar(self.lote('markdown-personal', self.declaracao(), charge))
        output = resumo(self.b.mes('2026-11'))
        self.assertIn('Total pessoal conhecido: **R$ 0,00**', output)
        self.assertIn('Responsabilidade pessoal a apurar', output)
        self.assertIn('valor integral R$ 100,00', output)

    def test_ajuste_somente_sua_parte_pessoal(self):
        charge = self.cobranca('charge', 10000, pessoal_centavos=5000, contexto='Metade do gasto é pessoal')
        adjustment = self.item('adjustment', 'ajuste', {
            'descricao': 'Estorno parcial da parte pessoal', 'data': '2026-11-15', 'meio': 'direto',
            'valor_centavos': -2000, 'pessoal_centavos': -1000, 'moeda': 'BRL',
            'origens': self.origem(), 'evidencia': 'informada', 'cobranca': 'charge', 'natureza': 'estorno',
            'contexto': 'Metade do estorno reduz a parte pessoal'})
        self.b.aplicar(self.lote('personal-adjustment', self.declaracao(), charge, adjustment))
        report = self.b.mes('2026-11')
        self.assertEqual(report['total_conhecido_centavos'], 4000)
        self.assertEqual(report['gastos_brutos_centavos'], 5000)
        self.assertEqual(report['ajustes_centavos'], -1000)
        self.assertEqual(report['total_integral_centavos'], 8000)
        self.assertEqual(report['terceiros_centavos'], 4000)

    def test_parcelas_futuras_mostra_compromissos_apos_horizonte(self):
        schedule = [{'data': f'2027-{month:02d}-10', 'valor_centavos': 500} for month in range(1, 7)]
        purchase = self.item('purchase', 'compra', {
            'descricao': 'Curso parcelado', 'data': '2027-01-10', 'valor_centavos': 3000,
            'moeda': 'BRL', 'cronograma': schedule, 'origens': self.origem()})
        self.b.aplicar(self.lote('long-schedule', self.declaracao(), purchase))
        report = self.b.mes('2027-01')
        self.assertEqual(len(report['previsoes_mes_e_tres_seguintes']), 4)
        self.assertEqual([x['data'] for x in report['parcelas_futuras']], [f'2027-{m:02d}-10' for m in range(1, 7)])

    def test_preparar_sem_fonte_valida_e_correcoes_exigem_versao_e_motivo(self):
        no_source = self.cobranca('bad')
        with self.assertRaises(ValueError):
            self.b.preparar(self.lote('bad', no_source))
        self.b.aplicar(self.lote('first', self.declaracao(), self.cobranca('c1')))
        old = self.b.exportar()['registros']['c1']
        update = self.cobranca('c1', 1200)
        with self.assertRaises(ValueError):
            self.b.preparar(self.lote('update-no-reason', self.declaracao(), self.item('c1','cobranca',update['dados'],versao_esperada=old['versao'])))
        self.b.aplicar(self.lote('update', self.item('c1','cobranca',update['dados'],versao_esperada=old['versao'],motivo='Correção conferida')))
        self.assertEqual(self.b.exportar()['registros']['c1']['versao'], 2)
        self.assertTrue(self.b.verificar()['integridade'])

    def test_falha_sql_nao_aplica_parte_do_lote(self):
        self.b.aplicar(self.lote('base', self.declaracao()))
        with contextlib.closing(sqlite3.connect(self.b.db)) as conn:
            conn.execute('BEGIN')
            conn.execute("CREATE TRIGGER rejeita BEFORE INSERT ON registros WHEN NEW.id='bad' BEGIN SELECT RAISE(ABORT,'falha injetada'); END")
            conn.commit()
        batch = self.lote('rollback', self.cobranca('good'), self.item('bad','pendencia',{'descricao':'falha','resolvida':False}))
        with self.assertRaises(sqlite3.IntegrityError):
            self.b.aplicar(batch)
        state = self.b.exportar()
        self.assertNotIn('good', state['registros'])
        self.assertNotIn('bad', state['registros'])
        self.assertNotIn('rollback', {r['id'] for r in state['lotes']})

    def test_correcao_com_id_inexistente_nao_cria_registro(self):
        self.b.aplicar(self.lote('inicial', self.declaracao(), self.cobranca('curso')))
        correcao = dict(self.cobranca('cruso', 1200), versao_esperada=1, motivo='Novo valor')
        for operacao in (self.b.preparar, self.b.aplicar):
            with self.assertRaisesRegex(ValueError, 'registro inexistente'):
                operacao(self.lote('corrigir', correcao))
        self.assertEqual(self.b.mes('2026-11')['total_conhecido_centavos'], 1000)

    def test_documento_exige_hash_e_bloqueia_troca_apos_previa(self):
        doc = Path(self.tmp.name) / 'recibo.txt'
        doc.write_text('Original')
        fonte = self.item('doc', 'fonte', dict(natureza='documento', data='2026-11-01', arquivo=doc.name))
        lote = self.lote('documento', fonte)
        with self.assertRaisesRegex(ValueError, 'sha256'):
            self.b.preparar(lote, doc.parent)
        fonte['dados']['sha256'] = hashfile(doc)
        self.b.preparar(lote, doc.parent)
        doc.write_text('Substituído')
        with self.assertRaisesRegex(ValueError, 'mudou desde a revisão'):
            self.b.aplicar(lote, doc.parent)
        self.assertEqual(self.b.exportar()['registros'], {})

    def test_consultas_reutilizam_estado_verificado(self):
        for consulta, args in [(self.b.mes, ['2026-11']), (self.b.renda, ['2026-11']),
                               (self.b.destinacao, ['2026-11']), (self.b.acertos, []), (self.b.aulas, [])]:
            with self.subTest(consulta=consulta.__name__), patch.object(self.b, 'exportar', wraps=self.b.exportar) as ler:
                consulta(*args)
                ler.assert_called_once()

    def test_backup_ignora_compilacao_mas_preserva_documentos(self):
        for pasta in ('app/src-tauri/target', 'node_modules', 'fontes/target'):
            caminho = self.b.raiz / pasta
            caminho.mkdir(parents=True)
            (caminho / 'teste').write_text('teste')
        destino = Path(self.tmp.name) / 'copia'
        restaurar(self.b.backup()['arquivo'], destino, exigir_base=True)
        self.assertFalse((destino / 'app/src-tauri/target').exists())
        self.assertFalse((destino / 'node_modules').exists())
        self.assertEqual((destino / 'fontes/target/teste').read_text(), 'teste')

    def test_falha_ao_criar_backup_bloqueia_mutacao(self):
        before = self.b.exportar()
        with patch.object(self.b, '_backup', side_effect=OSError('backup indisponível')):
            with self.assertRaises(OSError):
                self.b.aplicar(self.lote('must-not-apply', self.declaracao(), self.cobranca('c1')))
        self.assertEqual(before, self.b.exportar())

    def test_copia_interrompida_de_fonte_permite_repetir_lote(self):
        origem = Path(self.tmp.name) / 'origem.txt'
        origem.write_text('Documento sintético')
        fonte = self.item('fonte-teste','fonte',{'natureza':'documento','data':'2026-11-01','arquivo':origem.name,'sha256':hashfile(origem)})
        lote = self.lote('copia-interrompida',fonte)
        antes = self.b.exportar()

        def falha(arquivo, destino):
            Path(destino).write_bytes(b'parcial')
            raise OSError('falha de escrita simulada')

        with patch('nucleo.shutil.copyfile', side_effect=falha), self.assertRaises(OSError):
            self.b.aplicar(lote,origem.parent)
        self.assertEqual(self.b.exportar(),antes)
        self.assertEqual(list((self.b.raiz/'fontes').iterdir()),[])
        self.assertTrue(self.b.aplicar(lote,origem.parent)['aplicado'])
        self.assertTrue(self.b.verificar()['integridade'])

    def test_backup_restaura_hash_auditoria_e_totais(self):
        self.b.aplicar(self.lote('data', self.declaracao(), self.cobranca('c1', 2345)))
        original = self.b.mes('2026-11')['total_conhecido_centavos']
        archive = Path(self.b.backup()['arquivo'])
        restored = Path(self.tmp.name) / 'restaurado'
        self.assertTrue(restaurar(archive, restored)['base_presente'])
        clone = Base(restored, Path(self.tmp.name) / 'backups-restore')
        self.assertTrue(clone.verificar()['ok'])
        self.assertEqual(clone.mes('2026-11')['total_conhecido_centavos'], original)
        self.assertEqual(clone.exportar(), self.b.exportar())
        # Sidecar checksum detects changed archive bytes.
        archive.write_bytes(archive.read_bytes() + b'x')
        with self.assertRaises(ValueError):
            restaurar(archive, Path(self.tmp.name) / 'bad-restore')

    def test_restauracao_nao_sobrescreve_destino_existente(self):
        archive = Path(self.b.backup()['arquivo'])
        destination = Path(self.tmp.name) / 'existing'; destination.mkdir(); (destination/'keep').write_text('x')
        with self.assertRaises(ValueError):
            restaurar(archive, destination)
        self.assertEqual((destination/'keep').read_text(), 'x')

    def test_mes_recusa_documento_origem_adulterado(self):
        doc = Path(self.tmp.name) / 'fatura.txt'
        doc.write_text('Fatura 1')
        source = self.item('doc', 'fonte', {'natureza': 'documento', 'data': '2026-11-01', 'arquivo': doc.name, 'sha256': hashfile(doc)})
        self.b.aplicar(self.lote('doc-lot', source), doc.parent)
        self.assertTrue(self.b.verificar()['ok'])
        (self.base_dir / self.b.exportar()['registros']['doc']['dados']['armazenado']).write_text('Fatura alterada')
        with self.assertRaises(ValueError):
            self.b.mes('2026-11')

    def test_fatura_exige_natureza_explica_componente_externo(self):
        invoice_bad = self.item('invoice', 'fatura', {
            'descricao': 'Fatura', 'vencimento': '2026-11-20', 'total_centavos': 1000,
            'componentes': [{'descricao': 'Compra', 'valor_centavos': 1000, 'natureza': 'despesa'}],
            'origens': self.origem()})
        with self.assertRaises(ValueError):
            self.b.preparar(self.lote('bad-invoice', self.declaracao(), invoice_bad))
        invoice_good = self.item('invoice', 'fatura', {
            'descricao': 'Fatura', 'vencimento': '2026-11-20', 'total_centavos': 1000,
            'componentes': [{'descricao': 'Saldo anterior', 'valor_centavos': 1000, 'natureza': 'saldo_anterior'}],
            'origens': self.origem()})
        self.assertTrue(self.b.preparar(self.lote('good-invoice', self.declaracao(), invoice_good))['valido'])

    def test_fatura_divergente_gera_alerta_sem_fingir_corrupcao_sqlite(self):
        charge = self.cobranca('c1', 1000, vencimento='2026-11-20', data='2026-11-10')
        invoice = self.item('invoice', 'fatura', {
            'descricao': 'Fatura', 'vencimento': '2026-11-20', 'total_centavos': 1200,
            'componentes': [{'registro': 'c1'}], 'origens': self.origem()})
        self.b.aplicar(self.lote('divergent', self.declaracao(), charge, invoice))
        verification = self.b.verificar()
        self.assertFalse(verification['ok'])
        self.assertTrue(verification['integridade'])
        self.assertTrue(any('fatura diverge' in message for message in verification['avisos']))
        self.assertFalse(self.b.mes('2026-11')['levantamento_completo_declarado'])

    def test_mesmas_parcelas_nao_podem_ser_lancadas_duas_vezes_com_fontes_diferentes(self):
        purchase = self.item('purchase', 'compra', {
            'descricao': 'Compra parcelada', 'data': '2026-11-01', 'valor_centavos': 1000, 'moeda': 'BRL',
            'cronograma': [{'data': '2026-11-01', 'valor_centavos': 1000}], 'origens': self.origem('f1')})
        s1 = self.declaracao('f1', 'primeira fatura')
        s2 = self.declaracao('f2', 'segunda fatura')
        c1 = self.item('c1', 'cobranca', {**self.cobranca('tmp', 1000, vencimento='2026-11-20')['dados'], 'origens': self.origem('f1'), 'compra': 'purchase', 'parcela': 1})
        c2 = self.item('c2', 'cobranca', {**self.cobranca('tmp', 1000, vencimento='2026-11-20')['dados'], 'origens': self.origem('f2'), 'compra': 'purchase', 'parcela': 1})
        with self.assertRaises(ValueError):
            self.b.preparar(self.lote('duplicate-installment', s1, s2, purchase, c1, c2))

    def test_cli_resumo_markdown_usa_somente_raiz_temporaria(self):
        before = set(self.backups.glob('*')) if self.backups.exists() else set()
        command = [sys.executable, str(Path(__file__).resolve().parents[1] / 'financeiro.py'),
                   '--raiz', str(self.base_dir), '--backups', str(self.backups),
                   'mes', '2026-11', '--markdown']
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('# Gastos — 2026-11', result.stdout)
        after = set(self.backups.glob('*')) if self.backups.exists() else set()
        self.assertEqual(before, after)


if __name__ == '__main__':
    unittest.main()
