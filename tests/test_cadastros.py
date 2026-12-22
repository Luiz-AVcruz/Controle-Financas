"""Cenários de cadastro reais na fronteira de lotes, com base e backups temporários."""
import tempfile
import unittest
from pathlib import Path
from app_bridge import preparar, aplicar, consultar
from nucleo import Base, restaurar

class CadastroTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        raiz=Path(self.tmp.name)/'base';raiz.mkdir();self.b=Base(raiz,raiz.parent/'backups');self.b.iniciar()
    def salvar(self,**p):
        q=preparar(self.b,p);aplicar(self.b,q['lote']);return q
    def registros(self,t):return {i:r for i,r in self.b.exportar()['registros'].items() if r['tipo']==t}
    def categoria(self,nome='Educação',pai_id=None):
        p=dict(operacao='criar_categoria',nome=nome)
        if pai_id:p['pai_id']=pai_id
        q=self.salvar(**p);return next(x['id'] for x in q['lote']['registros'] if x['tipo']=='categoria')
    def test_categoria_herdada_e_previsao_substituida(self):
        pai=self.categoria();filha=self.categoria('Idiomas',pai)
        self.salvar(operacao='criar_compromisso',descricao='Aulas',inicio='2026-12-09',periodicidade_meses=1,valor_centavos=10000,pessoal_centavos=10000,categoria_id=filha)
        cid=next(iter(self.registros('compromisso')))
        s=consultar(self.b,'2026-12');self.assertEqual(len(s['analises']),12)
        self.assertEqual(s['analises'][0]['total_centavos'],10000)
        self.salvar(operacao='registrar_previsao',id=cid,versao=1,data='2026-11-20',ocorrencia='2026-12-09',vencimento='2026-12-09',meio='cartao',valor_centavos=10000,pessoal_centavos=10000)
        a=consultar(self.b,'2026-12')['analises'][0]
        self.assertEqual((a['realizado_centavos'],a['previsto_centavos'],a['total_centavos']),(10000,0,10000))
        self.assertEqual(a['categorias'][0]['id'],filha)
        with self.assertRaises(ValueError):preparar(self.b,dict(operacao='registrar_previsao',id=cid,versao=1,data='2026-11-20',ocorrencia='2026-12-09',vencimento='2026-12-09',meio='cartao',valor_centavos=10000,pessoal_centavos=10000))
    def test_gasto_dividido_nao_mistura_acertos(self):
        self.salvar(operacao='criar_despesa',descricao='Restaurante',data='2026-11-16',meio='cartao',vencimento='2026-12-09',valor_centavos=24000,pessoal_centavos=10833,acertos=[{'pessoa':'Pessoa A','valor_centavos':5334},{'pessoa':'Pessoa B','valor_centavos':5333},{'pessoa':'Pessoa C','valor_centavos':2500}])
        s=consultar(self.b,'2026-12');a=s['analises'][0]
        self.assertEqual(a['total_centavos'],10833)
        self.assertEqual(sum(x['total_centavos'] for x in a['categorias']),10833)
        self.assertEqual(sum(a['composicao'].values()),10833)
        self.assertEqual(sum(x['restante_centavos'] for x in s['acertos']['registros']),13167)
        ac=s['acertos']['registros'][0];self.salvar(operacao='liquidar',id=ac['id'],versao=ac['versao'],data='2026-11-16',valor_centavos=1000,motivo='Pagamento confirmado')
        self.assertEqual(consultar(self.b,'2026-12')['analises'][0]['total_centavos'],10833)
    def test_parcelas_com_divisao_e_acerto_compra_sem_dupla_alocacao(self):
        q=self.salvar(operacao='criar_compra',descricao='Compra dividida',data='2026-11-16',valor_centavos=10001,pessoal_centavos=4000,parcelas=3,primeiro_vencimento='2026-12-09',meio='cartao',cobrar_primeira=True,cronograma=[{'data':'2026-12-09','valor_centavos':3333,'pessoal_centavos':1333},{'data':'2027-01-09','valor_centavos':3333,'pessoal_centavos':1333},{'data':'2027-02-09','valor_centavos':3335,'pessoal_centavos':1334}],acertos=[{'pessoa':'Pessoa','valor_centavos':6001}])
        s=consultar(self.b,'2026-12');self.assertEqual([a['total_centavos'] for a in s['analises'][:3]],[1333,1333,1334])
        cob=next(iter(self.registros('cobranca')))
        with self.assertRaises(ValueError):preparar(self.b,dict(operacao='criar_acerto',descricao='Duplicação indevida',pessoa='Outra',valor_centavos=100,sentido='a_receber',cobranca=cob))

    def test_data_prevista_no_acerto_vinculado_e_no_avulso(self):
        self.salvar(operacao='criar_despesa', descricao='Compra', data='2026-12-01',
                    meio='direto', valor_centavos=15000, pessoal_centavos=0,
                    acertos=[dict(pessoa='Ana', valor_centavos=15000, data_prevista='2027-01-10')])
        self.salvar(operacao='criar_acerto', descricao='Compra de outra pessoa',
                    pessoa='Bia', sentido='a_pagar', valor_centavos=3000, data_prevista='2027-01-15')
        acertos = {a['pessoa']: a for a in self.b.acertos()['registros']}
        ana = acertos['Ana']
        self.assertEqual((ana['data'], ana['data_prevista']), ('2026-12-01', '2027-01-10'))
        self.assertEqual(acertos['Bia']['data_prevista'], '2027-01-15')
        relatorio = self.b.mes('2026-12')
        self.assertTrue(relatorio['tem_cobrancas_integrais_conhecidas'])
        self.assertEqual((relatorio['gastos_brutos_integral_centavos'], relatorio['gastos_brutos_centavos']),
                         (15000, 0))
        self.assertFalse(self.b.mes('2027-01')['tem_cobrancas_integrais_conhecidas'])
        editar = dict(operacao='editar', id=ana['id'], versao=ana['versao'], motivo='Revisar previsão')
        with self.assertRaises(ValueError):
            preparar(self.b, dict(editar, patch=dict(data_prevista='2027-02-31')))
        self.salvar(**editar, patch=dict(data_prevista='2027-02-10'))
        atual = next(a for a in self.b.acertos()['registros'] if a['id']==ana['id'])
        self.assertEqual(atual['data_prevista'], '2027-02-10')
        self.salvar(**dict(editar, versao=atual['versao']), patch=dict(data_prevista=None))
        sem_previsao = next(a for a in self.b.acertos()['registros'] if a['id']==ana['id'])
        self.assertNotIn('data_prevista', sem_previsao)
        self.assertEqual(sem_previsao['restante_centavos'], 15000)
    def test_classificacao_preserva_valor_e_desativacao(self):
        cid=self.categoria();self.salvar(operacao='criar_despesa',descricao='Livro',data='2026-12-01',meio='direto',valor_centavos=2000,pessoal_centavos=2000)
        rid=next(iter(self.registros('cobranca')));antes=self.b.mes('2026-12')['total_conhecido_centavos']
        q=self.salvar(operacao='classificar',ids=[rid],versoes={rid:1},categoria_id=cid,escopo='item')
        self.assertFalse(aplicar(self.b,q['lote'])['reaplicado']);self.assertEqual(self.b.mes('2026-12')['total_conhecido_centavos'],antes)
        self.salvar(operacao='editar_categoria',id=cid,versao=1,ativa=False)
        self.assertEqual(consultar(self.b,'2026-12')['analises'][0]['total_centavos'],2000)
        with self.assertRaises(ValueError):preparar(self.b,dict(operacao='classificar',ids=[rid],versoes={rid:2},categoria_id=cid))
    def test_terceiros_sem_devedor_e_debito_proprio_separados(self):
        self.salvar(operacao='criar_despesa',descricao='Mercado para outra pessoa',data='2026-12-01',meio='direto',valor_centavos=9000,pessoal_centavos=0)
        self.salvar(operacao='criar_acerto',descricao='Dívida anterior',pessoa='Colega',valor_centavos=4500,sentido='a_pagar')
        s=consultar(self.b,'2026-12');self.assertEqual(s['analises'][0]['total_centavos'],0)
        self.assertEqual(len(s['acertos']['registros']),1);self.assertEqual(s['acertos']['pessoas'][0]['a_pagar_centavos'],4500)

    def test_links_de_ferramentas_nao_bloqueiam_gravacao_de_acerto(self):
        origem = self.b.raiz / '.agents/skills/exemplo'
        origem.mkdir(parents=True)
        (origem / 'SKILL.md').write_text('Ferramenta de teste')
        atalhos = self.b.raiz / '.claude/skills'
        atalhos.mkdir(parents=True)
        (atalhos / 'exemplo').symlink_to('../../.agents/skills/exemplo')
        pedido = dict(operacao='criar_acerto', descricao='Acerto de teste', pessoa='Colega',
                      valor_centavos=20000, sentido='a_receber')
        lote = preparar(self.b, pedido)['lote']
        antes = self.b.exportar()

        link_na_fonte = self.b.raiz / 'fontes/atalho'
        link_na_fonte.symlink_to(origem / 'SKILL.md')
        with self.assertRaisesRegex(ValueError, 'Backup recusa links simbólicos'):
            aplicar(self.b, lote)
        self.assertEqual(self.b.exportar(), antes)
        link_na_fonte.unlink()

        resultado = aplicar(self.b, lote)
        self.assertTrue(resultado['aplicado'])
        self.assertFalse(aplicar(self.b, lote)['reaplicado'])
        self.assertEqual(len(self.registros('acerto')), 1)
        restaurado = self.b.raiz.parent / 'restaurado'
        restaurar(resultado['backup_anterior'], restaurado)
        self.assertEqual(Base(restaurado, self.b.backups).exportar(), antes)
        self.assertFalse((restaurado / '.agents').exists())
        self.assertFalse((restaurado / '.claude').exists())

    def test_pessoas_salvas_usam_saldo_pendente_e_preservam_historico(self):
        def acerto(nome, valor, sentido):
            return self.salvar(operacao='criar_acerto', descricao='Acerto de teste',
                               pessoa=nome, valor_centavos=valor, sentido=sentido)['previa'][0]['id']

        anterior = acerto('  BrUnO  ', 20000, 'a_receber')
        acerto('Bruno', 3500, 'a_pagar')
        acerto('Avulso', 1000, 'a_receber')
        self.salvar(operacao='liquidar', id=anterior, versao=1, valor_centavos=5000,
                    data='2026-11-19', motivo='Recebimento parcial')
        antes = self.b.acertos()['registros']
        self.salvar(operacao='salvar_pessoa_acerto', nome='Bruno')
        self.salvar(operacao='salvar_pessoa_acerto', nome='Pessoa sem acertos')
        acertos = consultar(self.b, '2026-12')['acertos']
        bruno, sem_acertos = acertos['pessoas_salvas']
        self.assertEqual((bruno['nome'], bruno['a_receber_centavos'], bruno['a_pagar_centavos']),
                         ('Bruno', 15000, 3500))
        self.assertEqual((sem_acertos['a_receber_centavos'], sem_acertos['a_pagar_centavos']), (0, 0))
        self.assertEqual(acertos['registros'], antes)
        with self.assertRaisesRegex(ValueError, 'já está salva'):
            preparar(self.b, dict(operacao='salvar_pessoa_acerto', nome=' bruno '))
        self.salvar(operacao='remover_pessoa_acerto', id=bruno['id'], versao=bruno['versao'])
        self.assertEqual(self.b.acertos()['registros'], antes)
        self.assertEqual(len(self.b.acertos()['pessoas_salvas']), 1)
        self.salvar(operacao='salvar_pessoa_acerto', nome='Bruno')
        self.assertEqual(self.b.acertos()['pessoas_salvas'][0]['id'], bruno['id'])

    def test_sem_responsabilidade_e_rateio_proporcional_nao_assumidos(self):
        with self.assertRaises(ValueError):preparar(self.b,dict(operacao='criar_despesa',descricao='Não informado',data='2026-12-01',meio='direto',valor_centavos=1000))
        with self.assertRaises(ValueError):preparar(self.b,dict(operacao='criar_compra',descricao='Dividida sem cronograma pessoal',data='2026-12-01',valor_centavos=1000,pessoal_centavos=500,parcelas=2,primeiro_vencimento='2026-12-09'))

    def test_primeira_parcela_herda_reclassificacao_da_compra(self):
        a=self.categoria('Categoria A');b=self.categoria('Categoria B')
        self.salvar(operacao='criar_compra',descricao='Curso',data='2026-11-16',valor_centavos=10000,pessoal_centavos=10000,parcelas=2,primeiro_vencimento='2026-12-09',categoria_id=a,cobrar_primeira=True,meio='cartao')
        cob,r=next(iter(self.registros('cobranca').items()));self.assertNotIn('categoria_id',r['dados'])
        self.salvar(operacao='classificar',ids=[cob],versoes={cob:1},categoria_id=b,escopo='origem')
        s=consultar(self.b,'2026-12')
        for mes in s['analises'][:2]:self.assertEqual(mes['categorias'][0]['id'],b)

    def test_editar_minha_parte_da_assinatura_muda_a_previsao(self):
        self.salvar(operacao='criar_compromisso', descricao='Plano', inicio='2027-01-10', periodicidade_meses=1,
                    valor_centavos=10000, pessoal_centavos=10000)
        rid = next(iter(self.registros('compromisso')))
        previsto = lambda: [a['previsto_centavos'] for a in consultar(self.b, '2027-01')['analises'][:3]]
        self.salvar(operacao='editar', id=rid, versao=1, patch={'pessoal_centavos': 4000}, motivo='Passei a dividir')
        self.assertEqual(previsto(), [4000] * 3)
        fases = self.registros('compromisso')[rid]['dados']['fases']
        fases.append(dict(desde='2027-03-10', valor_centavos=12000, pessoal_centavos=5000, moeda='BRL'))
        self.salvar(operacao='editar', id=rid, versao=2, patch={'fases': fases}, motivo='Novo preço')
        self.salvar(operacao='editar', id=rid, versao=3, patch={'pessoal_centavos': 3000}, motivo='Nova divisão')
        self.assertEqual(previsto(), [3000, 3000, 5000])
        fases = self.registros('compromisso')[rid]['dados']['fases']
        fases[0]['pessoal_centavos'] = 2000
        self.salvar(operacao='editar', id=rid, versao=4, patch={'fases': fases}, motivo='Parte por preço')
        with self.assertRaisesRegex(ValueError, 'Altere sua parte em cada um'):
            preparar(self.b, dict(operacao='editar', id=rid, versao=5, patch={'pessoal_centavos': 1000}, motivo='Sem efeito'))

    def test_mudar_inicio_da_assinatura_acompanha_o_primeiro_preco(self):
        self.salvar(operacao='criar_compromisso', descricao='Plano', inicio='2027-01-10', periodicidade_meses=1,
                    valor_centavos=10000, pessoal_centavos=10000)
        rid = next(iter(self.registros('compromisso')))
        for versao, inicio in enumerate(('2027-02-15', '2027-01-05'), 1):
            self.salvar(operacao='editar', id=rid, versao=versao, patch={'inicio': inicio}, motivo='Data corrigida')
            self.assertEqual(self.registros('compromisso')[rid]['dados']['fases'][0]['desde'], inicio)
        self.salvar(operacao='registrar_previsao', id=rid, versao=3, ocorrencia='2027-01-05', data='2026-12-20',
                    vencimento='2027-01-05', meio='cartao', valor_centavos=10000, pessoal_centavos=10000)
        with self.assertRaisesRegex(ValueError, 'Há cobrança em uma data'):
            preparar(self.b, dict(operacao='editar', id=rid, versao=3, patch={'inicio': '2027-01-08'}, motivo='Outra data'))

    def test_registrar_mensalidade_nao_duplica_aulas_nem_debita_creditos(self):
        cat=self.categoria('Música')
        fonte=next(iter(self.registros('fonte')));orig=[{'fonte':fonte,'localizador':'Declaração sintética'}]
        self.b.aplicar({'id':'saldo-aulas','registros':[{'id':'aula','tipo':'aulas','dados':{'professor':'Professor','data':'2026-11-16','saldo_aulas':5,'precisao':'estimado','origens':orig,'contexto':'Saldo já pago; janeiro retoma mensalidade','mensalidade_centavos':44000,'retoma_pagamento_mes':'2027-01','categoria_id':cat,'origens_classificacao':orig}}]})
        self.assertEqual(consultar(self.b,'2027-01')['analises'][0]['total_centavos'],44000)
        self.salvar(operacao='registrar_previsao',id='aula',versao=1,ocorrencia_mes='2027-01',data='2027-01-03',meio='direto',valor_centavos=44000,pessoal_centavos=44000)
        s=consultar(self.b,'2027-01');a=s['analises'][0]
        self.assertEqual((a['realizado_centavos'],a['aulas_centavos'],a['total_centavos']),(44000,0,44000))
        self.assertEqual(s['analises'][1]['total_centavos'],44000)
        self.assertEqual(self.registros('aulas')['aula']['dados']['saldo_aulas'],5)
        self.assertEqual(a['categorias'][0]['id'],cat)

    def test_classificar_previsao_pela_origem(self):
        a=self.categoria('A');b=self.categoria('B');fonte=next(iter(self.registros('fonte')));orig=[{'fonte':fonte,'localizador':'Declaração sintética'}]
        self.b.aplicar({'id':'previsao-inicial','registros':[{'id':'prev','tipo':'previsao','dados':{'descricao':'Compromisso', 'mes':'2026-12','valor_centavos':1000,'pessoal_centavos':1000,'moeda':'BRL','referencia':'financeira','precisao':'informada','origens':orig,'contexto':'Pessoal declarado','origens_contexto':orig,'categoria_id':a,'origens_classificacao':orig}}]})
        self.salvar(operacao='registrar_previsao',id='prev',versao=1,data='2026-11-16',meio='cartao',vencimento='2026-12-09',valor_centavos=1000,pessoal_centavos=1000)
        cob=next(iter(self.registros('cobranca')))
        self.salvar(operacao='classificar',ids=[cob],versoes={cob:1},categoria_id=b,escopo='origem')
        self.assertEqual(self.registros('previsao')['prev']['dados']['categoria_id'],b)
        self.assertNotIn('categoria_id',self.registros('cobranca')[cob]['dados'])
