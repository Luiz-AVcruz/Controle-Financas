"""Categorias e análise mensal em bases temporárias."""
import copy
from pathlib import Path
import tempfile
import unittest

from analise import analisar_mes, resolver_categoria
from nucleo import Base, VERSAO


class CategoriasAnaliseTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        raiz=Path(self.tmp.name)/'base'; raiz.mkdir()
        self.b=Base(raiz,Path(self.tmp.name)/'backups'); self.b.iniciar()
        self.origem=[{'fonte':'declaracao','localizador':'exemplo sintético'}]
        self.fonte={'id':'declaracao','tipo':'fonte','dados':{
            'natureza':'declaracao','data':'2026-11-16','texto':'Dados de teste, sem relação com transações reais.'}}

    def item(self,id_,tipo,dados,**extra):
        return dict(id=id_,tipo=tipo,dados=dados,**extra)

    def lote(self,*itens):
        entradas=[self.fonte]
        entradas.extend(itens)
        return {'id':'teste-'+str(len(self.b.exportar()['lotes'])),'registros':entradas}

    def categoria(self,id_,nome,pai_id=None,ativa=True):
        dados={'nome':nome,'ativa':ativa,'origens':self.origem}
        if pai_id is not None: dados['pai_id']=pai_id
        return self.item(id_,'categoria',dados)

    def compra(self,id_='compra',categoria_id=None):
        dados={'descricao':'Curso parcelado','data':'2026-11-20','valor_centavos':3000,
            'moeda':'BRL','cronograma':[
                {'data':'2026-11-20','valor_centavos':1000,'pessoal_centavos':600},
                {'data':'2026-12-20','valor_centavos':1000,'pessoal_centavos':600},
                {'data':'2027-01-20','valor_centavos':1000,'pessoal_centavos':600}],
            'pessoal_centavos':1800,'contexto':'Divisão pessoal declarada.',
            'origens_contexto':self.origem,'origens':self.origem}
        if categoria_id is not None:
            dados.update(categoria_id=categoria_id,origens_classificacao=self.origem)
        return self.item(id_,'compra',dados)

    def previsao(self,id_,mes='2026-12',valor=700,pessoal=500,referencia='financeira',**extra):
        dados={'descricao':'Despesa prevista','mes':mes,'valor_centavos':valor,
            'pessoal_centavos':pessoal,'moeda':'BRL','origens':self.origem,
            'referencia':referencia,'precisao':'estimada'}
        if pessoal is not None:
            dados.update(contexto='Responsabilidade declarada.',origens_contexto=self.origem)
        dados.update(extra)
        return self.item(id_,'previsao',dados)

    def cobranca(self,id_,data='2026-12-05',valor=800,pessoal=500,**extra):
        dados={'descricao':'Cobrança teste','data':data,'meio':'direto',
            'valor_centavos':valor,'pessoal_centavos':pessoal,'moeda':'BRL',
            'origens':self.origem,'evidencia':'informada',
            'contexto':'Responsabilidade declarada.','origens_contexto':self.origem}
        dados.update(extra)
        if dados.get('categoria_id') is not None:
            dados.setdefault('origens_classificacao',self.origem)
        return self.item(id_,'cobranca',dados)

    def test_hierarquia_irmaos_unicos_sem_ciclo_e_limitada_a_dois_niveis(self):
        self.b.aplicar(self.lote(self.categoria('educacao','Educação'),
            self.categoria('idiomas','Idiomas','educacao')))
        duplicada=self.categoria('idiomas-2',' IDIOMAS ','educacao')
        with self.assertRaisesRegex(ValueError,'duplicado'):
            self.b.preparar({'id':'irmao-duplicado','registros':[duplicada]})
        with self.assertRaisesRegex(ValueError,'dois níveis'):
            self.b.preparar({'id':'terceiro-nivel','registros':[self.categoria('ingles','Inglês','idiomas')]})
        ciclo=self.item('educacao','categoria',{'nome':'Educação','ativa':True,
            'pai_id':'idiomas','origens':self.origem},versao_esperada=1,motivo='Teste de ciclo')
        with self.assertRaisesRegex(ValueError,'Ciclo'):
            self.b.preparar({'id':'ciclo','registros':[ciclo]})
        self.assertEqual(VERSAO,1)

    def test_classificacao_exige_categoria_e_fonte_e_null_explicito_desliga_heranca(self):
        compra=self.compra(categoria_id='idiomas')
        self.b.aplicar(self.lote(self.categoria('educacao','Educação'),
            self.categoria('idiomas','Idiomas','educacao'),compra))
        charge=self.cobranca('c1',data='2026-11-20',valor=1000,pessoal=600,
            compra='compra',parcela=1,categoria_id=None)
        self.b.aplicar({'id':'classificacao-null','registros':[charge]})
        rs=self.b.exportar()['registros']
        self.assertIsNone(resolver_categoria(rs,'c1'))
        missing_source=self.cobranca('c2',data='2026-12-20',valor=1000,pessoal=600,
            compra='compra',parcela=2,categoria_id='idiomas')
        missing_source['dados'].pop('origens_classificacao')
        with self.assertRaisesRegex(ValueError,'origem da classificação'):
            self.b.preparar({'id':'sem-fonte-categoria','registros':[missing_source]})
        missing_category=self.cobranca('c3',data='2026-12-20',valor=1000,pessoal=600,
            categoria_id='inexistente',origens_classificacao=self.origem)
        with self.assertRaisesRegex(ValueError,'Referência inválida'):
            self.b.preparar({'id':'sem-categoria','registros':[missing_category]})

    def test_desativar_preserva_vinculo_antigo_e_bloqueia_nova_atribuicao(self):
        compra=self.compra(categoria_id='idiomas')
        self.b.aplicar(self.lote(self.categoria('educacao','Educação'),
            self.categoria('idiomas','Idiomas','educacao'),compra))
        categoria=self.item('educacao','categoria',{'nome':'Educação','ativa':False,'origens':self.origem},
            versao_esperada=1,motivo='Categoria encerrada')
        self.b.aplicar({'id':'desativar-pai','registros':[categoria]})
        existente=self.item('compra','compra',dict(self.b.exportar()['registros']['compra']['dados'],
            descricao='Descrição corrigida'),versao_esperada=1,motivo='Correção de texto')
        self.b.preparar({'id':'preservar-antigo','registros':[existente]})
        nova=self.compra('nova',categoria_id='idiomas')
        with self.assertRaisesRegex(ValueError,'inativa'):
            self.b.preparar({'id':'nova-classificacao','registros':[nova]})

    def test_cobranca_de_aula_substitui_plano_e_nao_duplica_total(self):
        aula=self.item('marina','aulas',{'professor':'Marina','data':'2026-11-15',
            'saldo_aulas':5,'precisao':'estimado','origens':self.origem,
            'contexto':'Mensalidade planejada após créditos.','pagamento_centavos':44000,
            'pagamento_mes':'2026-11','mensalidade_centavos':44000,
            'retoma_pagamento_mes':'2026-12'})
        cobertura=self.item('cobertura','cobertura',{'mes':'2026-12','completa':True,
            'observacao':'Cobertura sintética para o teste.'})
        self.b.aplicar(self.lote(aula,cobertura))
        antes=self.b.mes('2026-12')
        self.assertEqual(antes['planos_aulas_mes'][0]['valor_centavos'],44000)
        self.assertFalse(antes['levantamento_completo_declarado'])
        pagamento=self.cobranca('pagamento-marina',data='2026-12-10',valor=44000,pessoal=44000,
            aulas='marina',ocorrencia_mes='2026-12')
        self.b.aplicar({'id':'pagamento-marina','registros':[pagamento]})
        depois=self.b.mes('2026-12')
        self.assertEqual(depois['planos_aulas_mes'],[])
        analise=analisar_mes(self.b.exportar()['registros'],depois)
        self.assertEqual((analise['realizado_centavos'],analise['aulas_centavos'],
            analise['total_centavos']),(44000,0,44000))
        item=next(x for x in analise['itens'] if x['id']=='pagamento-marina')
        self.assertEqual(item['naturezas'],['recorrente'])
        duplicada=self.cobranca('pagamento-marina-2',data='2026-12-11',valor=100,
            pessoal=100,aulas='marina',ocorrencia_mes='2026-12')
        with self.assertRaisesRegex(ValueError,'já cobrada nesse mês'):
            self.b.preparar({'id':'duplicata-aulas','registros':[duplicada]})

    def test_previsao_financeira_avulsa_impede_cobertura_completa(self):
        cobertura=self.item('cobertura','cobertura',{'mes':'2026-12','completa':True,
            'observacao':'Cobertura sintética para o teste.'})
        prevista=self.previsao('prevista-sem-cobranca',valor=700,pessoal=None)
        self.b.aplicar(self.lote(cobertura,prevista))
        report=self.b.mes('2026-12')
        self.assertFalse(report['levantamento_completo_declarado'])
        self.assertTrue(any('previsão financeira avulsa sem cobrança' in x for x in report['avisos']))
        analise=analisar_mes(self.b.exportar()['registros'],report)
        self.assertEqual(analise['previsto_centavos'],0)
        self.assertEqual(len(analise['fora_total']),1)

    def test_previsao_valida_contexto_mes_e_substituicao_unica(self):
        invalida=self.previsao('sem-contexto',pessoal=500)
        invalida['dados'].pop('contexto'); invalida['dados'].pop('origens_contexto')
        with self.assertRaisesRegex(ValueError,'contexto'):
            self.b.preparar(self.lote(invalida))
        data_fora=self.previsao('data-fora',data='2027-01-01')
        with self.assertRaisesRegex(ValueError,'pertencer ao mês'):
            self.b.preparar(self.lote(data_fora))
        pred=self.previsao('p1')
        c1=self.cobranca('c1',previsao='p1')
        c2=self.cobranca('c2',previsao='p1')
        with self.assertRaisesRegex(ValueError,'já substituída'):
            self.b.preparar(self.lote(pred,c1,c2))
        conflict=self.cobranca('c3',previsao='p1',compra='outro',parcela=1)
        with self.assertRaisesRegex(ValueError,'não mais de um'):
            self.b.preparar(self.lote(pred,conflict))

    def test_acerto_compra_limite_e_exclusividade_com_acertos_de_parcelas(self):
        purchase=self.compra()
        purchase['dados'].update(valor_centavos=10000,pessoal_centavos=7000,
            cronograma=[{'data':'2026-11-20','valor_centavos':10000,'pessoal_centavos':7000}])
        acerto=self.item('acerto-compra','acerto',{'descricao':'Parte de terceiro','pessoa':'Pessoa A',
            'valor_centavos':3000,'moeda':'BRL','situacao':'acertado','sentido':'a_receber',
            'origens':self.origem,'compra':'compra'})
        self.b.aplicar(self.lote(purchase,acerto))
        self.assertEqual(self.b.acertos()['registros'][0]['restante_centavos'],0)
        acima=copy.deepcopy(acerto); acima.update(id='acerto-excedente')
        acima['dados']['pessoa']='Pessoa B'
        acima['dados']['valor_centavos']=3001
        with self.assertRaisesRegex(ValueError,'parte de terceiros da compra'):
            self.b.preparar({'id':'excedente-compra','registros':[acima]})
        cobranca=self.cobranca('charge',data='2026-11-20',valor=10000,pessoal=7000,
            compra='compra',parcela=1)
        acerto_cobranca=self.item('acerto-cobranca','acerto',{'descricao':'Acerto na parcela',
            'pessoa':'Pessoa B','valor_centavos':500,'moeda':'BRL','situacao':'acertado',
            'sentido':'a_receber','origens':self.origem,'cobranca':'charge'})
        with self.assertRaisesRegex(ValueError,'não coexistem'):
            self.b.preparar({'id':'dois-niveis-acerto','registros':[cobranca,acerto_cobranca]})

    def test_analise_soma_realizado_previsoes_e_aulas_sem_recontar_previsao_substituida(self):
        compra=self.compra(categoria_id='idiomas')
        compra['dados']['renovacao_automatica']=True
        compromisso=self.item('contrato','compromisso',{
            'descricao':'Aula periódica','inicio':'2026-12-10','periodicidade_meses':2,
            'fases':[{'desde':'2026-12-10','valor_centavos':500,'pessoal_centavos':400,'moeda':'BRL'}],
            'origens':self.origem,'pessoal_centavos':400,'contexto':'Custo pessoal declarado.',
            'origens_contexto':self.origem,'categoria_id':'educacao','origens_classificacao':self.origem})
        aula=self.item('aula','aulas',{'professor':'Professor Teste','data':'2026-11-15',
            'saldo_aulas':4,'precisao':'estimado','origens':self.origem,'contexto':'Plano sintético.',
            'pagamento_centavos':40000,'pagamento_mes':'2026-11','mensalidade_centavos':5000,
            'retoma_pagamento_mes':'2026-12','categoria_id':'educacao','origens_classificacao':self.origem})
        p_avulsa=self.previsao('avulsa',valor=500,pessoal=350,categoria_id='idiomas',
            origens_classificacao=self.origem)
        p_substituida=self.previsao('substituida',valor=800,pessoal=500,categoria_id='educacao',
            origens_classificacao=self.origem)
        p_estrangeira=self.previsao('estrangeira',valor=2000,pessoal=None,moeda='USD')
        p_servico=self.previsao('servico',valor=3000,pessoal=None,referencia='servico')
        charge_nov=self.cobranca('c-nov',data='2026-11-20',valor=1000,pessoal=600,
            compra='compra',parcela=1)
        charge_dec=self.cobranca('c-dec',data='2026-12-05',valor=800,pessoal=500,
            previsao='substituida')
        ajuste=self.item('estorno','ajuste',{'descricao':'Estorno parcial','data':'2026-11-22',
            'meio':'direto','valor_centavos':-100,'pessoal_centavos':-100,'moeda':'BRL',
            'origens':self.origem,'evidencia':'informada','natureza':'estorno','cobranca':'c-nov',
            'contexto':'Estorno pessoal.','origens_contexto':self.origem})
        categorias=[self.categoria('educacao','Educação'),self.categoria('idiomas','Idiomas','educacao')]
        self.b.aplicar(self.lote(*categorias,compra,compromisso,aula,p_avulsa,p_substituida,
            p_estrangeira,p_servico,charge_nov,charge_dec,ajuste))
        rs=self.b.exportar()['registros']
        novembro=analisar_mes(rs,self.b.mes('2026-11'))
        self.assertEqual((novembro['realizado_centavos'],novembro['previsto_centavos'],
            novembro['aulas_centavos'],novembro['total_centavos']),(500,0,0,500))
        dezembro=analisar_mes(rs,self.b.mes('2026-12'))
        self.assertEqual((dezembro['realizado_centavos'],dezembro['previsto_centavos'],
            dezembro['aulas_centavos'],dezembro['total_centavos']),(500,1350,5000,6850))
        self.assertEqual(sum(x['total_centavos'] for x in dezembro['categorias']),6850)
        self.assertEqual(sum(x['aulas_centavos'] for x in dezembro['categorias']),5000)
        self.assertEqual(sum(x['total_centavos'] for x in dezembro['categorias_principais']),6850)
        self.assertEqual(sum(x['aulas_centavos'] for x in dezembro['categorias_principais']),5000)
        self.assertFalse(any(x['id_registro']=='substituida' for x in dezembro['itens']))
        self.assertFalse(any(x['id_registro']=='servico' for x in dezembro['itens']))
        self.assertEqual(len(dezembro['fora_total']),1)
        self.assertTrue(any('cobertura não declarada' in x for x in dezembro['avisos']))
        charges={x['id']:x for x in dezembro['itens']}
        self.assertEqual(charges['c-dec']['categoria_id'],'educacao')
        self.assertEqual(charges['contrato:ocorrencia:2026-12-10']['naturezas'],['recorrente','periodico'])
        self.assertEqual(charges['compra:parcela:2']['naturezas'],['recorrente'])
        self.assertEqual(VERSAO,1)


if __name__=='__main__':
    unittest.main()
