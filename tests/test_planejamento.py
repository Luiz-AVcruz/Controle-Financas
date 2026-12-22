"""Planejamento hipotético sem alterar os registros financeiros."""
import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import tempfile
import tarfile
import unittest
from unittest import mock

from app_bridge import consultar, planejamento, preparar
from nucleo import Base, restaurar
from planejamento_normalizacao import validar_cenario


class PlanejamentoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raiz = Path(self.tmp.name) / 'base'
        self.raiz.mkdir()
        self.b = Base(self.raiz, Path(self.tmp.name) / 'backups')
        self.b.iniciar()
        self.proximo_mes = self.somar_mes(dt.date.today().replace(day=1), 1)

    @staticmethod
    def somar_mes(data, quantidade):
        n = data.year * 12 + data.month - 1 + quantidade
        return data.replace(year=n // 12, month=n % 12 + 1)

    def data(self, deslocamento=0):
        return (dt.date.today() + dt.timedelta(days=deslocamento)).isoformat()

    @staticmethod
    def mes(data):
        return data.isoformat()[:7]

    def salvar_registro(self, pedido):
        lote = preparar(self.b, pedido)['lote']
        self.b.aplicar(lote)
        return next(r['id'] for r in lote['registros']
                    if r['tipo'] in ('compromisso', 'compra'))

    def compromisso(self, descricao='Serviço sintético', valor=10001, pessoal=6001):
        inicio = self.proximo_mes.isoformat()
        pedido = dict(operacao='criar_compromisso', descricao=descricao, inicio=inicio,
                      periodicidade_meses=1, valor_centavos=valor,
                      pessoal_centavos=pessoal)
        return self.salvar_registro(pedido)

    def hash_financeiro(self):
        # A exportação contém registros financeiros, lotes e auditoria, nunca opções de cenário.
        payload = json.dumps(self.b.exportar(), ensure_ascii=False, sort_keys=True,
                             separators=(',', ':')).encode()
        return hashlib.sha256(payload).hexdigest()

    def simular(self, cenario):
        return planejamento(self.b, {'acao': 'simular', 'cenario': cenario})

    def test_saldo_mensal_usa_custo_integral_e_identifica_primeiro_negativo(self):
        self.compromisso(valor=15000, pessoal=10000)
        inicio = self.mes(self.proximo_mes)
        trimestre = [self.mes(self.somar_mes(self.proximo_mes, i)) for i in range(3)]
        cenario = dict(nome='Caixa', inicio=inicio, saldo=dict(
            mes=inicio, inicial_centavos=12000, renda_mensal_centavos=4000))
        anterior = self.hash_financeiro()
        resultado = self.simular(cenario)['saldo_projetado']
        self.assertEqual([m['saldo_centavos'] for m in resultado['meses'][:3]], [1000, -10000, -21000])
        self.assertEqual(resultado['primeiro_negativo'], trimestre[1])
        self.assertEqual(resultado['meses'][0]['gasto_centavos'], 15000)
        self.assertIsNone(self.simular(dict(cenario, inicio=trimestre[1]))['saldo_projetado'])
        salvo = planejamento(self.b, dict(acao='salvar', cenario=cenario))['cenario']
        self.assertEqual(salvo['saldo'], cenario['saldo'])
        self.assertEqual(self.hash_financeiro(), anterior)

    def test_estorno_abatido_na_fatura_anterior_so_reduz_o_caixa_uma_vez(self):
        from planejamento_calculo import _estornos_antecipados

        rs = {
            'f': dict(tipo='fatura', dados=dict(total_centavos=10000, vencimento='2026-12-09',
                                               componentes=[dict(registro='compra')])),
            'p': dict(tipo='pagamento', dados=dict(fatura='f', valor_centavos=9000, moeda='BRL')),
            'a': dict(tipo='ajuste', dados=dict(natureza='estorno', cobranca='compra',
                                               valor_centavos=-1000, vencimento='2027-01-09',
                                               moeda='BRL', evidencia='documentada')),
            'pend': dict(tipo='pendencia', dados=dict(resolvida=True)),
        }
        self.assertEqual(_estornos_antecipados(rs), {})
        rs['pend']['dados'].update(classe='conciliacao', registro='f')
        self.assertEqual(_estornos_antecipados(rs), {'2026-12': -1000, '2027-01': 1000})
        rs['p']['dados']['valor_centavos'] = 9001
        self.assertEqual(_estornos_antecipados(rs), {})

    def test_saldo_considera_so_baixas_efetivas_do_periodo(self):
        inicio = self.data()[:7]
        saldo = dict(mes=inicio, inicial_centavos=10000, renda_mensal_centavos=0)
        planejamento(self.b, dict(acao='salvar_saldo_base', saldo=saldo))
        for sentido, valor in [('a_receber', 3000), ('a_pagar', 800)]:
            pedido = dict(operacao='criar_acerto', descricao='Acerto', pessoa='Colega',
                          valor_centavos=5000, sentido=sentido)
            lote = preparar(self.b, pedido)['lote']
            self.b.aplicar(lote)
            alvo = next(r['id'] for r in lote['registros'] if r['tipo'] == 'acerto')
            baixa = dict(operacao='liquidar', id=alvo, versao=1, valor_centavos=valor,
                         data=self.data(), motivo='Parcial')
            self.b.aplicar(preparar(self.b, baixa)['lote'])
        meses = consultar(self.b, inicio)['saldo_base']['projecao']['meses']
        self.assertEqual(meses[0]['recebido_centavos'], 3000)
        self.assertEqual(meses[0]['pago_centavos'], 800)
        self.assertEqual([m['saldo_centavos'] for m in meses], [12200] * 12)
        futuro = self.mes(self.proximo_mes)
        cenario = dict(nome='Futuro', inicio=futuro, saldo=dict(saldo, mes=futuro))
        self.assertEqual(self.simular(cenario)['saldo_projetado']['meses'][0]['saldo_centavos'], 10000)

    def cobranca_de_terceiro(self, rid, valor, pessoal, vencimento, pessoa='Colega'):
        origem = [dict(fonte='fonte-' + rid, localizador='Sintético')]
        self.b.aplicar(dict(id='lote-' + rid, registros=[
            dict(id='fonte-' + rid, tipo='fonte', dados=dict(
                natureza='declaracao', data=self.data(), texto='Sintético ' + rid)),
            dict(id=rid, tipo='cobranca', dados=dict(
                descricao='Jantar', data=self.data(), vencimento=vencimento, meio='cartao', moeda='BRL',
                valor_centavos=valor, pessoal_centavos=pessoal, evidencia='informada', origens=origem,
                contexto='Rateio sintético', origens_contexto=origem)),
            dict(id='acerto-' + rid, tipo='acerto', dados=dict(
                descricao='Jantar', pessoa=pessoa, data=self.data(), valor_centavos=valor - pessoal,
                moeda='BRL', sentido='a_receber', situacao='pendente', cobranca=rid, origens=origem)),
        ]))
        return 'acerto-' + rid

    def dar_baixa(self, acerto, valor, data=None):
        versao = self.b.exportar()['registros'][acerto]['versao']
        self.b.aplicar(preparar(self.b, dict(operacao='liquidar', id=acerto, versao=versao, motivo='Pagou',
                                             valor_centavos=valor, data=data or self.data()))['lote'])

    def test_parte_de_terceiro_e_gasto_ate_a_baixa_e_depois_abate_o_mes_da_despesa(self):
        inicio = self.mes(self.proximo_mes)
        seguinte = self.somar_mes(self.proximo_mes, 1)
        primeira = self.cobranca_de_terceiro('jantar', 10000, 4000, self.proximo_mes.isoformat())
        segunda = self.cobranca_de_terceiro('almoco', 5000, 1000, seguinte.isoformat())
        planejamento(self.b, dict(acao='salvar_saldo_base', saldo=dict(
            mes=inicio, inicial_centavos=20000, renda_mensal_centavos=0)))

        def projecao():
            return consultar(self.b, inicio)['saldo_base']['projecao']

        antes = projecao()
        self.assertEqual([m['saldo_centavos'] for m in antes['meses'][:2]], [10000, 5000])
        self.assertEqual(antes['a_receber_centavos'], 10000)
        self.dar_baixa(primeira, 2500)
        self.dar_baixa(segunda, 4000)
        depois = projecao()
        self.assertEqual([m['recebido_centavos'] for m in depois['meses'][:3]], [2500, 4000, 0])
        self.assertEqual([m['gasto_centavos'] for m in depois['meses'][:2]], [10000, 5000])
        self.assertEqual([m['saldo_centavos'] for m in depois['meses'][:2]], [12500, 11500])
        self.assertEqual(depois['a_receber_centavos'], 3500)

    def test_baixa_anterior_ao_saldo_informado_nao_conta_duas_vezes(self):
        inicio = self.mes(self.proximo_mes)
        acerto = self.cobranca_de_terceiro('jantar', 10000, 4000, self.proximo_mes.isoformat())
        self.dar_baixa(acerto, 1000)
        self.dar_baixa(acerto, 1000, self.data(-3))
        saldo = dict(mes=inicio, inicial_centavos=20000, renda_mensal_centavos=0)

        def recebido():
            return consultar(self.b, inicio)['saldo_base']['projecao']['meses'][0]['recebido_centavos']

        planejamento(self.b, dict(acao='salvar_saldo_base', saldo=saldo))
        self.assertEqual(recebido(), 0)
        self.dar_baixa(acerto, 500)
        self.dar_baixa(acerto, 700, self.data(-3))
        self.assertEqual(recebido(), 500)
        # Mudar só a renda preserva a data do saldo; informar outro saldo a renova.
        planejamento(self.b, dict(acao='salvar_saldo_base', saldo=dict(saldo, renda_mensal_centavos=100)))
        self.assertEqual(recebido(), 500)
        planejamento(self.b, dict(acao='salvar_saldo_base', saldo=dict(saldo, inicial_centavos=20500)))
        self.assertEqual(recebido(), 0)

    def test_saldo_sem_data_usa_a_gravacao_do_arquivo(self):
        inicio = self.mes(self.proximo_mes)
        acerto = self.cobranca_de_terceiro('jantar', 10000, 4000, self.proximo_mes.isoformat())
        self.dar_baixa(acerto, 6000, self.data(-1))
        arquivo = self.b.db.with_name('saldo-base.json')
        arquivo.write_text(json.dumps(dict(mes=inicio, inicial_centavos=20000, renda_mensal_centavos=0)))
        for dias, esperado in ((3, 6000), (0, 0)):
            instante = (dt.datetime.now() - dt.timedelta(days=dias)).timestamp()
            os.utime(arquivo, (instante, instante))
            meses = consultar(self.b, inicio)['saldo_base']['projecao']['meses']
            self.assertEqual(meses[0]['recebido_centavos'], esperado)

    def test_saldo_da_visao_geral_fica_separado_de_novos_gastos_simulados(self):
        self.compromisso(valor=15000, pessoal=10000)
        inicio = self.mes(self.proximo_mes)
        self.assertIsNone(consultar(self.b, inicio)['saldo_base']['projecao'])
        saldo = dict(mes=inicio, inicial_centavos=20000, renda_mensal_centavos=0)
        padrao = planejamento(self.b, dict(acao='salvar_saldo_base', saldo=saldo))
        self.assertEqual(len(padrao['projecao']['meses']), 12)
        gasto_novo = dict(tipo='pontual', descricao='Compra de teste',
                         data=self.proximo_mes.isoformat(), integral=15000, pessoal=15000)
        hipotese = self.simular(dict(nome='Compra nova', inicio=inicio, saldo=saldo, adicoes=[gasto_novo]))
        self.assertEqual(hipotese['saldo_projetado']['primeiro_negativo'], inicio)
        atual = consultar(self.b, inicio)['saldo_base']
        self.assertEqual(atual, padrao)
        self.assertEqual(atual['projecao']['meses'][0]['saldo_centavos'], 5000)

    def test_saldo_base_invalido_nao_bloqueia_consulta_e_e_preservado_ao_reconfigurar(self):
        arquivo = self.b.db.with_name('saldo-base.json')
        original = b'{saldo invalido'
        arquivo.write_bytes(original)

        consulta = consultar(self.b, self.mes(self.proximo_mes))
        self.assertEqual(consulta['saldo_base']['parametros'], None)
        self.assertIsNone(consulta['saldo_base']['projecao'])
        self.assertIn('inválido', consulta['saldo_base']['avisos'][0])

        saldo = dict(mes=self.mes(self.proximo_mes), inicial_centavos=20000,
                     renda_mensal_centavos=0)
        atualizado = planejamento(self.b, dict(acao='salvar_saldo_base', saldo=saldo))
        backups = list((Path(self.tmp.name) / 'backups').glob('*.tar.gz'))
        preservou = False
        for caminho in backups:
            with tarfile.open(caminho, 'r:gz') as backup:
                membros = [m for m in backup.getmembers() if m.name.endswith('/saldo-base.json')]
                preservou |= any(backup.extractfile(m).read() == original for m in membros)
        self.assertTrue(preservou)
        parametros = atualizado['parametros']
        self.assertEqual({k: parametros[k] for k in saldo}, saldo)
        self.assertTrue(parametros['informado_em'])
        self.assertEqual(atualizado['avisos'], [])
        self.assertEqual(consultar(self.b, self.mes(self.proximo_mes))['saldo_base']['parametros'], parametros)

    def test_saldo_ilegivel_ou_fora_dos_limites_permite_consulta_e_exige_backup(self):
        arquivo = self.b.db.with_name('saldo-base.json')
        mes = self.mes(self.proximo_mes)
        saldo = dict(mes=mes, inicial_centavos=0, renda_mensal_centavos=100)
        for conteudo in (b'[]', b'\xff', json.dumps(dict(saldo, mes='9999-12')).encode(),
                         json.dumps(dict(saldo, inicial_centavos=2**53-1)).encode()):
            arquivo.write_bytes(conteudo)
            resultado = consultar(self.b, mes)['saldo_base']
            self.assertTrue(resultado['avisos'])
            self.assertIsNone(resultado['projecao'])
        with mock.patch.object(self.b, '_backup', side_effect=OSError('sem espaço')):
            with self.assertRaises(OSError):
                planejamento(self.b, dict(acao='salvar_saldo_base', saldo=saldo))
        self.assertEqual(arquivo.read_bytes(), conteudo)

    def test_saldo_base_invalido_nao_mascara_falha_da_base(self):
        self.b.db.with_name('saldo-base.json').write_text('{inválido', encoding='utf-8')
        with mock.patch.object(self.b, '_snapshot_verificado', side_effect=RuntimeError('falha da base')):
            with self.assertRaisesRegex(RuntimeError, 'falha da base'):
                consultar(self.b, self.mes(self.proximo_mes))

    def test_lista_vazia_duas_opcoes_persistem_backup_restauro_e_exclusao(self):
        self.assertEqual(planejamento(self.b, {'acao': 'listar'}), {'cenarios': []})
        primeiro = planejamento(self.b, {'acao': 'salvar', 'cenario': {
            'nome': 'Ajuste de custo', 'inicio': self.mes(self.proximo_mes),
            'alteracoes': [], 'adicoes': []}})['cenario']
        segundo = planejamento(self.b, {'acao': 'salvar', 'cenario': {
            'nome': 'Curso novo', 'inicio': self.mes(self.proximo_mes),
            'alteracoes': [], 'adicoes': []}})['cenario']
        self.assertNotEqual(primeiro['id'], segundo['id'])
        self.assertEqual({c['id'] for c in planejamento(self.b, {'acao': 'listar'})['cenarios']},
                         {primeiro['id'], segundo['id']})

        backup = self.b.backup()['arquivo']
        recuperada = Path(self.tmp.name) / 'recuperada'
        restaurar(backup, recuperada)
        clone = Base(recuperada, Path(self.tmp.name) / 'backups-recuperados')
        self.assertEqual({c['id'] for c in planejamento(clone, {'acao': 'listar'})['cenarios']},
                         {primeiro['id'], segundo['id']})
        self.assertEqual(planejamento(self.b, {'acao': 'excluir', 'id': primeiro['id']}), {})
        self.assertEqual([c['id'] for c in planejamento(self.b, {'acao': 'listar'})['cenarios']],
                         [segundo['id']])

    def test_cenario_vazio_e_alteracoes_nao_reescrevem_fatos_futuros(self):
        compromisso = self.compromisso()
        mes = self.mes(self.proximo_mes)
        # Uma cobrança já lançada numa ocorrência futura é fato protegido.
        lote = preparar(self.b, dict(operacao='registrar_previsao', id=compromisso,
            versao=1, data=self.data(), vencimento=self.proximo_mes.isoformat(),
            ocorrencia=self.proximo_mes.isoformat(), meio='cartao', valor_centavos=10001,
            pessoal_centavos=6001))['lote']
        self.b.aplicar(lote)
        cobranca = next(r['id'] for r in lote['registros'] if r['tipo'] == 'cobranca')
        vazio = {'nome': 'Sem mudanças', 'inicio': mes, 'alteracoes': [], 'adicoes': []}
        resultado = self.simular(vazio)
        self.assertEqual(set(resultado), {'meses', 'acumulado', 'sem_efeito'})
        self.assertEqual(len(resultado['meses']), 12)
        self.assertEqual(resultado['meses'][0]['atual'],
                         {'integral': 10001, 'pessoal': 6001, 'cartao_integral': 10001, 'parcial': False})
        self.assertTrue({'integral', 'pessoal', 'parcial'} <= set(resultado['meses'][0]['atual']))
        self.assertEqual(resultado['meses'][0]['diferenca'],
                         {'integral': 0, 'pessoal': 0, 'parcial': 0,
                          'cartao_integral': 0})

        fato = next(i for i in resultado['meses'][0]['itens']
                    if i['origem'] == cobranca and i['atual'] is not None)
        item = next(i for i in resultado['meses'][1]['itens']
                    if i['origem'] == compromisso and i['previsto'])
        proximo_item = next(i for i in resultado['meses'][2]['itens']
                            if i['origem'] == compromisso and i['previsto'])
        cenario = copy.deepcopy(vazio)
        cenario['alteracoes'] = [
            {'chave': item['chave'], 'origem': item['origem'], 'mes': item['data'][:7],
             'data': item['data'], 'escopo': 'serie', 'acao': 'alterar',
             'integral': 14003, 'pessoal': 9001},
            {'chave': proximo_item['chave'], 'origem': proximo_item['origem'],
             'mes': resultado['meses'][2]['mes'], 'data': proximo_item['data'],
             'escopo': 'item', 'acao': 'remover'},
        ]
        resultado = self.simular(cenario)
        fato = next(i for i in resultado['meses'][0]['itens'] if i['origem'] == cobranca)
        self.assertEqual(fato['atual'], {'integral': 10001, 'pessoal': 6001})
        self.assertEqual(fato['simulado'], fato['atual'])
        self.assertEqual(fato['meio'], 'cartao')
        atualizada = next(i for i in resultado['meses'][1]['itens']
                          if i['chave'] == item['chave'])
        self.assertEqual(atualizada['simulado'], {'integral': 14003, 'pessoal': 9001})
        proximo = next(i for i in resultado['meses'][2]['itens']
                       if i['chave'] == proximo_item['chave'])
        self.assertIsNone(proximo['simulado'])
        terceiro = next(i for i in resultado['meses'][3]['itens']
                        if i['origem'] == item['origem'])
        self.assertEqual(terceiro['simulado'], {'integral': 14003, 'pessoal': 9001})

        self.b.aplicar(preparar(self.b, dict(operacao='registrar_previsao', id=compromisso,
            versao=1, data=self.data(), vencimento=item['data'], ocorrencia=item['data'],
            meio='cartao', valor_centavos=10001, pessoal_centavos=6001))['lote'])
        novamente = self.simular(cenario)
        self.assertNotIn(item['chave'], novamente['sem_efeito'])
        self.assertEqual(novamente['meses'][1]['diferenca']['pessoal'], 0)
        self.assertEqual(novamente['meses'][3]['diferenca']['pessoal'], 3000)

    def test_regra_de_serie_com_ancora_fora_da_janela_aplicada_nao_e_sem_efeito(self):
        compromisso = self.compromisso()
        mes_atual = dt.date.today().replace(day=1)
        cenario = {'nome': 'Série iniciada antes da janela',
            'inicio': self.mes(self.proximo_mes), 'alteracoes': [{
                'chave': f'{compromisso}:ocorrencia:{mes_atual.isoformat()}',
                'origem': compromisso, 'mes': self.mes(mes_atual),
                'data': mes_atual.isoformat(), 'escopo': 'serie', 'acao': 'alterar',
                'integral': 14003, 'pessoal': 9001}], 'adicoes': []}

        resultado = self.simular(cenario)
        previsto = next(i for i in resultado['meses'][0]['itens']
                        if i['origem'] == compromisso and i['previsto'])
        self.assertEqual(previsto['simulado'], {'integral': 14003, 'pessoal': 9001})
        self.assertEqual(resultado['sem_efeito'], [])

    def test_regra_de_serie_totalmente_sobreposta_por_item_e_sem_efeito(self):
        inicio = self.proximo_mes.isoformat()
        lote = preparar(self.b, dict(operacao='criar_compromisso',
            descricao='Compromisso anual sintético', inicio=inicio,
            periodicidade_meses=12, valor_centavos=10001, pessoal_centavos=6001))['lote']
        self.b.aplicar(lote)
        compromisso = next(r['id'] for r in lote['registros']
                           if r['tipo'] == 'compromisso')
        vazio = {'nome': 'Sem mudanças', 'inicio': self.mes(self.proximo_mes),
                 'alteracoes': [], 'adicoes': []}
        previsto = next(i for i in self.simular(vazio)['meses'][0]['itens']
                        if i['origem'] == compromisso and i['previsto'])
        serie = {'chave': previsto['chave'], 'origem': compromisso,
            'mes': previsto['mes'], 'data': previsto['data'], 'escopo': 'serie',
            'acao': 'alterar', 'integral': 14003, 'pessoal': 9001}
        item = {'chave': previsto['chave'], 'origem': compromisso,
            'mes': previsto['mes'], 'data': previsto['data'], 'escopo': 'item',
            'acao': 'alterar', 'integral': 12003, 'pessoal': 8001}

        resultado = self.simular({**vazio, 'alteracoes': [serie, item]})
        linha = next(i for i in resultado['meses'][0]['itens']
                     if i['chave'] == previsto['chave'])
        self.assertEqual(linha['simulado'], {'integral': 12003, 'pessoal': 8001})
        self.assertEqual(resultado['sem_efeito'], [serie['chave']])

    def test_adicoes_pontual_assinatura_fatura_e_parcelas_preservam_centavos(self):
        inicio = self.proximo_mes
        cenario = {'nome': 'Novos gastos', 'inicio': self.mes(inicio), 'alteracoes': [],
            'adicoes': [
                {'descricao': 'Avulso', 'tipo': 'pontual', 'data': inicio.isoformat(),
                 'integral': 10001, 'pessoal': 3333},
                {'descricao': 'Plano', 'tipo': 'assinatura', 'data': inicio.isoformat(),
                 'integral': 1000, 'pessoal': 500, 'intervalo': 2,
                 'fim': (self.somar_mes(inicio, 4) + dt.timedelta(days=1)).isoformat(),
                 'meio': 'cartao'},
                {'descricao': 'Fatura prevista', 'tipo': 'fatura', 'data': inicio.isoformat(),
                 'integral': 2000, 'pessoal': 1200},
                {'descricao': 'Compra dividida', 'tipo': 'parcelado', 'data': inicio.isoformat(),
                 'integral': 10001, 'pessoal': 5000, 'parcelas': 3, 'meio': 'cartao'},
            ]}
        resultado = self.simular(cenario)
        itens = [i for m in resultado['meses'] for i in m['itens']
                 if i['descricao'] == 'Compra dividida']
        self.assertEqual(len(itens), 3)
        self.assertEqual(sum(i['simulado']['integral'] for i in itens), 10001)
        self.assertEqual(sum(i['simulado']['pessoal'] for i in itens), 5000)
        self.assertEqual(sum(m['diferenca']['integral'] for m in resultado['meses']), 25002)
        self.assertEqual(sum(m['diferenca']['pessoal'] for m in resultado['meses']), 11033)
        self.assertEqual(sum(m['diferenca']['cartao_integral'] for m in resultado['meses']), 15001)
        self.assertEqual({i['meio'] for m in resultado['meses'] for i in m['itens']
                          if i['descricao'] == 'Compra dividida'}, {'cartao'})

    def test_metadados_opcionais_de_aula_sao_persistidos_e_validados(self):
        aula = {'professor': ' Sérgio ', 'quantidade': 8, 'unitario': 7000, 'pacote': True}
        cenario = {'nome': 'Aulas', 'inicio': self.mes(self.proximo_mes), 'alteracoes': [], 'adicoes': [
            {'descricao': 'Aulas de Sérgio', 'tipo': 'pontual', 'data': self.proximo_mes.isoformat(),
             'integral': 56000, 'pessoal': 56000, 'aula': aula}]}
        normalizado = validar_cenario(cenario)
        self.assertEqual(normalizado['adicoes'][0]['aula'],
                         {'professor': 'Sérgio', 'quantidade': 8, 'unitario': 7000, 'pacote': True})
        planejamento(self.b, {'acao': 'salvar', 'cenario': cenario})
        self.assertEqual(planejamento(self.b, {'acao': 'listar'})['cenarios'][0]['adicoes'][0]['aula'],
                         normalizado['adicoes'][0]['aula'])
        for invalid in (
            dict(aula, professor='  '), dict(aula, quantidade=True), dict(aula, quantidade=0),
            dict(aula, unitario=0), dict(aula, unitario=6001), dict(aula, pacote=1), dict(aula, extra=True),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validar_cenario({**cenario, 'adicoes': [{**cenario['adicoes'][0], 'aula': invalid}]})
        with self.assertRaises(ValueError):
            validar_cenario({**cenario, 'adicoes': [{**cenario['adicoes'][0], 'tipo': 'fatura'}]})

    def test_parte_desconhecida_nao_vira_zero_ou_valor_inventado(self):
        compromisso = self.compromisso('Parte desconhecida', 9000, None)
        mes = self.mes(self.proximo_mes)
        antes = self.hash_financeiro()
        cenario = {'nome': 'Com novo gasto', 'inicio': mes, 'alteracoes': [], 'adicoes': [
            {'descricao': 'Novo curso', 'tipo': 'pontual', 'data': self.proximo_mes.isoformat(),
             'integral': 1000, 'pessoal': 1000}]}
        resultado = self.simular(cenario)
        item = next(i for i in resultado['meses'][0]['itens'] if i['origem'] == compromisso)
        self.assertIsNone(item['atual']['pessoal'])
        self.assertEqual(self.hash_financeiro(), antes)

    def test_salvar_cenarios_nao_muda_hash_da_base_financeira(self):
        self.compromisso()
        antes = self.hash_financeiro()
        sqlite_antes = hashlib.sha256(self.b.db.read_bytes()).digest()
        for nome in ('Plano A', 'Plano B'):
            planejamento(self.b, {'acao': 'salvar', 'cenario': {
                'nome': nome, 'inicio': self.mes(self.proximo_mes),
                'alteracoes': [], 'adicoes': []}})
        self.assertEqual(self.hash_financeiro(), antes)
        self.assertEqual(hashlib.sha256(self.b.db.read_bytes()).digest(), sqlite_antes)


if __name__ == '__main__':
    unittest.main()
