"""Agenda, créditos y proyección sin descontar saldos por inferencia."""
import copy
import datetime as dt
from pathlib import Path
import tempfile
import unittest

from aulas import construir_aulas, consultar_aulas, validar_aulas
from nucleo import Base


def fixture_records():
    source = {'tipo': 'fonte', 'versao': 1, 'dados': {
        'natureza': 'declaracao', 'data': '2026-11-15', 'texto': 'Exemplo sintético'}}
    common = {'data': '2026-11-15', 'origens': [{'fonte': 'f', 'localizador': 'Contexto teste'}],
              'contexto': 'Saldos de teste'}
    idiomas = {'tipo': 'aulas', 'versao': 1, 'dados': dict(common,
        professor='Professor de idiomas', saldo_aulas=5, precisao='estimado', mensalidade_centavos=52000,
        retoma_pagamento_mes='2027-01', meses_sem_mensalidade=['2026-12'], valor_aula_centavos=6500)}
    musica = {'tipo': 'aulas', 'versao': 1, 'dados': dict(common,
        professor='Professor de música', saldo_aulas=6, precisao='confirmado', total_aulas=10,
        realizadas=4, valor_pacote_centavos=48000, valor_aula_centavos=6000)}
    return {'f': source, 'aulas-idiomas': idiomas, 'aulas-musica': musica}


def add_agenda(rs, rid, inicio, dias, pausas=()):
    rs['agenda-' + rid] = {'tipo': 'agenda_aulas', 'versao': 1, 'dados': {
        'aulas': rid, 'inicio': inicio, 'dias_semana': list(dias), 'pausas': list(pausas),
        'origens': [{'fonte': 'f', 'localizador': 'Agenda de teste'}]}}


class CalendarioAulasTest(unittest.TestCase):
    def setUp(self):
        self.rs = fixture_records()
        add_agenda(self.rs, 'aulas-idiomas', '2026-11-16', (0, 2),
                   ({'inicio': '2026-12-28', 'fim': '2026-12-31'},))
        add_agenda(self.rs, 'aulas-musica', '2026-11-16', (2,))
        validar_aulas(self.rs)

    def test_fortnightly_change_preserves_prior_schedule_and_reprices_forecast(self):
        agenda = self.rs['agenda-aulas-musica']['dados']
        agenda['regras'] = [dict(inicio='2026-12-09', dias_semana=[2],
                                intervalo=2, valor_centavos=36000)]
        validar_aulas(self.rs)
        result = consultar_aulas(self.rs, '2026-12', hoje='2026-11-26')
        self.assertEqual([s['data'] for s in result['sessoes'] if s['aulas']=='aulas-musica'],
                         ['2026-12-02', '2026-12-09', '2026-12-23'])
        next_package = next(p for p in result['previsoes'] if p['aulas']=='aulas-musica')
        self.assertEqual((next_package['data'], next_package['valor_centavos']),
                         ('2027-01-20', 36000))

    def test_weekly_cycles_are_independent_and_payment_replaces_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'base'; root.mkdir()
            b = Base(root, Path(tmp) / 'backups'); b.iniciar()
            records = fixture_records()
            b.aplicar({'id': 'seed', 'registros': [
                dict(id=i, tipo=r['tipo'], dados=r['dados']) for i, r in records.items()]})
            rid = 'aulas-idiomas'
            b.aplicar(construir_aulas(b, dict(operacao='configurar_cobranca_aulas',
                aulas_id=rid, versao=1, motivo='Cobrança fixa semanal',
                plano=dict(inicio='2026-11-16', modo='fixo', periodicidade='semanal',
                           valor_centavos=26000, creditos=4))))
            def previsoes():
                return [p['ciclo'] for p in b.mes('2026-11')['planos_aulas_mes']]
            self.assertEqual(previsoes(), ['2026-11-16', '2026-11-23', '2026-11-30'])
            pedido = dict(operacao='pagar_aulas', aulas_id=rid, versao=2, data='2026-11-23',
                          ciclo='2026-11-23', quantidade=4, valor_centavos=26000,
                          meio='direto', motivo='Pagamento do ciclo')
            b.aplicar(construir_aulas(b, pedido))
            self.assertEqual(previsoes(), ['2026-11-16', '2026-11-30'])
            result = consultar_aulas(b.exportar()['registros'], '2026-11', hoje='2026-11-25')
            professor = next(p for p in result['professores'] if p['id']==rid)
            self.assertEqual(professor['saldo_real'], 9)
            with self.assertRaisesRegex(ValueError, 'ciclo já registrada'):
                construir_aulas(b, dict(pedido, versao=3))

    def test_monthly_and_annual_anchors_keep_original_day(self):
        for periodicidade, inicio, esperadas in (
            ('mensal', '2027-01-31', ['2027-01-31', '2027-02-28', '2027-03-31']),
            ('anual', '2028-02-29', ['2028-02-29', '2029-02-28']),
        ):
            data = self.rs['aulas-idiomas']['dados']
            data['planos_cobranca'] = [dict(inicio=inicio, modo='fixo', periodicidade=periodicidade,
                                           valor_centavos=26000, creditos=4)]
            resultados = []
            for dia in esperadas:
                rel = consultar_aulas(self.rs, dia[:7], hoje='2026-11-26')
                resultados.extend(p['ciclo'] for p in rel['previsoes']
                                  if 'ciclo' in p and p['data'][:7] == dia[:7])
            self.assertEqual(resultados, esperadas)

    def test_manual_packages_do_not_project_and_automatic_waits_for_first_uncovered_lesson(self):
        rid = 'aulas-musica'
        dados = self.rs[rid]['dados']
        for saldo, primeira in ((1, '2026-11-25'), (0, '2026-11-18'), (-1, '2026-11-18')):
            dados['saldo_aulas'] = saldo
            dados['planos_cobranca'] = [dict(inicio='2026-11-16', modo='pontual_manual')]
            proj = consultar_aulas(self.rs, '2026-11', hoje='2026-11-18')
            self.assertFalse(any(p['aulas']==rid for p in proj['previsoes']))
            dados['planos_cobranca'] = [dict(inicio='2026-11-16', modo='pontual_automatico',
                                            valor_centavos=18000, creditos=4)]
            proj = consultar_aulas(self.rs, '2026-11', hoje='2026-11-18')
            self.assertEqual(next(p['data'] for p in proj['previsoes'] if p['aulas']==rid), primeira)
            self.assertEqual(next(p['saldo_real'] for p in proj['professores'] if p['id']==rid), saldo)
        self.rs['agenda-aulas-musica']['dados']['pausas'] = [
            dict(inicio='2026-11-18', fim='2026-11-18')]
        proj = consultar_aulas(self.rs, '2026-11', hoje='2026-11-18')
        self.assertEqual(next(p['data'] for p in proj['previsoes'] if p['aulas']==rid), '2026-11-25')

    def test_monthly_cost_survives_zero_balance_and_paused_week(self):
        nov = consultar_aulas(self.rs, '2026-11', hoje='2026-11-18')
        jan = consultar_aulas(self.rs, '2027-01', hoje='2026-11-18')
        idiomas_nov = [p for p in nov['previsoes'] if p['aulas'] == 'aulas-idiomas']
        idiomas_jan = [p for p in jan['previsoes'] if p['aulas'] == 'aulas-idiomas']
        self.assertTrue(any(p['competencia'] == '2027-01' and p['valor_centavos'] == 52000 for p in idiomas_nov))
        self.assertEqual([p['competencia'] for p in idiomas_jan if p['tipo'] == 'mensalidade'][:2],
                         ['2027-01', '2027-02'])
        roger = next(p for p in consultar_aulas(self.rs, '2027-01', hoje='2026-11-18')['professores']
                     if p['id'] == 'aulas-musica')
        self.assertEqual(roger['saldo_inicial'], 6)

    def test_credit_requires_paid_personal_bill_for_same_teacher_and_competence(self):
        movement = {'tipo': 'movimento_aulas', 'versao': 1, 'dados': {
            'aulas': 'aulas-idiomas', 'data': '2026-11-18', 'quantidade': 8,
            'natureza': 'credito', 'precisao': 'confirmado',
            'origens': [{'fonte': 'f', 'localizador': 'Pagamento'}]}}
        unlinked = copy.deepcopy(self.rs); unlinked['move'] = movement
        with self.assertRaisesRegex(ValueError, 'exige vínculo'):
            validar_aulas(unlinked)
        linked = copy.deepcopy(self.rs)
        linked['bill'] = {'tipo': 'cobranca', 'versao': 1, 'dados': {
            'valor_centavos': 52000, 'pessoal_centavos': 0, 'moeda': 'BRL',
            'evidencia': 'informada', 'data': '2026-11-18'}}
        movement['dados'].update(cobranca='bill', competencia='2026-11')
        linked['move'] = movement
        with self.assertRaisesRegex(ValueError, 'confirma pagamento'):
            validar_aulas(linked)
        linked['bill']['dados']['pessoal_centavos'] = 52000
        with self.assertRaisesRegex(ValueError, 'Professor ou competência'):
            validar_aulas(linked)

    def test_professor_musica_no_class_extends_package_forecast(self):
        base = consultar_aulas(self.rs, '2026-11', hoje='2026-11-18')
        expected = next(p for p in base['previsoes'] if p['aulas'] == 'aulas-musica' and p['tipo'] == 'pacote')
        self.assertEqual(expected['data'], '2026-12-30')
        moved = copy.deepcopy(self.rs)
        moved['sessao-aulas-musica-2026-12-02'] = {'tipo': 'sessao_aula', 'versao': 1,
            'dados': {'aulas': 'aulas-musica', 'data': '2026-12-02', 'data_original': '2026-12-02',
                      'estado': 'nao_aconteceu', 'extra': False,
                      'origens': [{'fonte': 'f', 'localizador': 'Cancelada'}]}}
        validar_aulas(moved)
        delayed = next(p for p in consultar_aulas(moved, '2026-11', hoje='2026-11-18')['previsoes']
                       if p['aulas'] == 'aulas-musica' and p['tipo'] == 'pacote')
        self.assertEqual(delayed['data'], '2027-01-06')

    def test_late_real_package_removes_old_estimate_and_uses_actual_credit_count(self):
        late = copy.deepcopy(self.rs)
        late['real-package'] = {'tipo': 'cobranca', 'versao': 1, 'dados': {
            'valor_centavos': 50000}}
        late['package-movement'] = {'tipo': 'movimento_aulas', 'versao': 1, 'dados': {
            'aulas': 'aulas-musica', 'data': '2026-12-31', 'quantidade': 10,
            'natureza': 'credito', 'precisao': 'confirmado', 'cobranca': 'real-package',
            'origens': [{'fonte': 'f', 'localizador': 'Pagamento real'}]}}
        projection = consultar_aulas(late, '2026-11', hoje='2026-11-18')
        packages = [p for p in projection['previsoes']
                    if p['aulas'] == 'aulas-musica' and p['tipo'] == 'pacote']
        self.assertNotIn('2026-12-30', [p['data'] for p in packages])
        self.assertEqual(packages[0]['data'], '2027-03-10')
        self.assertEqual(packages[0]['valor_centavos'], 48000)

    def test_cancel_app_created_credit_cancels_its_charge_atomically(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'base'; root.mkdir()
            b = Base(root, Path(td) / 'backups'); b.iniciar()
            records = fixture_records()
            b.aplicar({'id': 'seed', 'registros': [dict(id=i, tipo=r['tipo'], dados=r['dados'])
                         for i, r in records.items()]})
            pay = construir_aulas(b, {'operacao': 'pagar_aulas', 'aulas_id': 'aulas-musica',
                'versao': 1, 'data': dt.date.today().isoformat(), 'quantidade': 10,
                'valor_centavos': 48000, 'meio': 'direto', 'motivo': 'Registrar pacote correto'})
            b.aplicar(pay)
            state = b.exportar()['registros']
            movement_id = next(i for i, r in state.items() if r['tipo'] == 'movimento_aulas')
            movement = state[movement_id]
            cancel = construir_aulas(b, {'operacao': 'corrigir_movimento_aulas',
                'aulas_id': 'aulas-musica', 'versao': 2, 'id': movement_id,
                'movimento_versao': movement['versao'], 'anulado': True,
                'motivo': 'Cancelar pacote lançado por engano'})
            b.aplicar(cancel)
            state = b.exportar()['registros']
            bill = state[movement['dados']['cobranca']]
            self.assertTrue(state[movement_id]['dados']['anulado'])
            self.assertTrue(bill['dados']['anulado'])
            self.assertEqual(state['aulas-musica']['dados']['saldo_aulas'], 6)

    def test_real_package_replaces_prior_package_estimate(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'base'; backups = Path(td) / 'backups'
            root.mkdir(parents=True); b = Base(root, backups); b.iniciar()
            records = fixture_records()
            b.aplicar({'id': 'seed', 'registros': [dict(id=i, tipo=r['tipo'], dados=r['dados'])
                         for i, r in records.items()]})
            agenda = construir_aulas(b, {'operacao': 'configurar_aulas', 'aulas_id': 'aulas-musica',
                'versao': 1, 'inicio': '2026-11-16', 'dias_semana': [2], 'pausas': [], 'motivo': 'Configurar quarta'})
            b.aplicar(agenda)
            today = dt.date.today().isoformat()
            charge = {'id': 'charge', 'tipo': 'cobranca', 'dados': {
                'descricao': 'Pacote Professor de música', 'data': today, 'meio': 'direto',
                'valor_centavos': 48000, 'pessoal_centavos': 48000, 'moeda': 'BRL',
                'evidencia': 'informada', 'origens': [{'fonte': 'f', 'localizador': 'Pagamento'}],
                'contexto': 'Exemplo', 'origens_contexto': [{'fonte': 'f', 'localizador': 'Pagamento'}]}}
            b.aplicar({'id': 'charge-seed', 'registros': [charge]})
            # Re-apply a valid external synthetic payment as the package event
            # and link it in one batch for projection deduplication coverage.
            pay = construir_aulas(b, {'operacao': 'pagar_aulas', 'aulas_id': 'aulas-musica',
                'versao': 2, 'data': today, 'quantidade': 10, 'valor_centavos': 48000,
                'cobranca_id': 'charge', 'motivo': 'Registrar pacote pago'})
            b.aplicar(pay)
            state = b.exportar()['registros']
            projection = consultar_aulas(state, '2026-11', hoje='2026-11-18')
            package_dates = [p['data'] for p in projection['previsoes']
                             if p['aulas'] == 'aulas-musica' and p['tipo'] == 'pacote']
            self.assertNotIn('2026-12-30', package_dates)

    def test_stale_second_payment_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'base'; root.mkdir(); b = Base(root, Path(td) / 'backups'); b.iniciar()
            records = fixture_records()
            b.aplicar({'id': 'seed', 'registros': [dict(id=i, tipo=r['tipo'], dados=r['dados'])
                         for i, r in records.items()]})
            p = {'operacao': 'pagar_aulas', 'aulas_id': 'aulas-musica', 'versao': 1,
                 'data': dt.date.today().isoformat(), 'quantidade': 10, 'valor_centavos': 48000,
                 'meio': 'direto', 'motivo': 'Registrar pacote Professor de música'}
            one = construir_aulas(b, p); two = construir_aulas(b, p)
            b.aplicar(one)
            with self.assertRaises(ValueError):
                b.aplicar(two)
            rs = b.exportar()['registros']
            self.assertEqual(sum(1 for r in rs.values() if r['tipo'] == 'cobranca'), 1)
            self.assertEqual(sum(1 for r in rs.values() if r['tipo'] == 'movimento_aulas'), 1)


if __name__ == '__main__':
    unittest.main()
