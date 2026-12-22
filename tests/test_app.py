"""Integração em base temporária: desktop, lotes e liquidações reais."""
import copy
import datetime as dt
import unittest
from unittest.mock import patch
import test_acertos as fixtures
from app_bridge import preparar, aplicar, consultar, planejamento
from nucleo import Base, restaurar, hashfile

class DesktopTest(unittest.TestCase):
    setUp=fixtures.AcertosTest.setUp
    acerto=fixtures.AcertosTest.acerto
    lote=fixtures.AcertosTest.lote
    def inicial(self):
        self.b.aplicar(self.lote(self.acerto('a','Pessoa',5334,cobranca='jantar')))
    def pagar(self,valor):
        return preparar(self.b,dict(operacao='liquidar',id='a',versao=self.b.exportar()['registros']['a']['versao'],valor_centavos=valor,data='2026-11-16',motivo='Recebimento confirmado'))
    def test_liquidacao_futura_bloqueada_ao_criar_quitar_e_editar(self):
        self.inicial()
        amanha = (dt.date.today() + dt.timedelta(days=1)).isoformat()
        for pedido in [dict(operacao='liquidar', id='a', versao=1, valor_centavos=5334),
                       dict(operacao='liquidar_todos', pessoa='Pessoa', sentido='a_receber', versoes={'a': 1})]:
            with self.assertRaisesRegex(ValueError, 'Liquidação futura'):
                preparar(self.b, dict(pedido, data=amanha, motivo='Teste de data'))
        aplicar(self.b, self.pagar(1000)['lote'])
        movimento = self.b.acertos()['registros'][0]['liquidacoes'][0]
        with self.assertRaisesRegex(ValueError, 'Liquidação futura'):
            preparar(self.b, dict(operacao='editar', id=movimento['id'], versao=1,
                                  patch=dict(data=amanha), motivo='Correção de data'))
        self.assertEqual(self.b.acertos()['registros'][0]['restante_centavos'], 4334)

    def test_projecao_reusa_meses_consultados_na_mesma_leitura(self):
        mes = dt.date.today().isoformat()[:7]
        saldo = dict(mes=mes, inicial_centavos=10000, renda_mensal_centavos=5000)
        esperado = planejamento(self.b, dict(acao='salvar_saldo_base', saldo=saldo))
        with patch.object(self.b, '_mes', wraps=self.b._mes) as relatorio:
            atual = consultar(self.b, mes)
            self.assertEqual(relatorio.call_count, 12)
        self.assertEqual(atual['saldo_base']['projecao'], esperado['projecao'])

    def test_parcial_quitar_repetir_e_restaurar(self):
        self.inicial();antes=self.b.mes('2026-12')
        lote=self.pagar(2000)['lote'];aplicar(self.b,lote)
        self.assertFalse(aplicar(self.b,lote)['reaplicado'])
        a=self.b.acertos()['registros'][0];self.assertEqual(a['versao'],2);self.assertEqual((a['liquidado_centavos'],a['restante_centavos']),(2000,3334))
        aplicar(self.b,self.pagar(3334)['lote']);self.assertEqual(self.b.acertos()['pessoas'],[])
        self.assertEqual(self.b.mes('2026-12')['total_conhecido_centavos'],antes['total_conhecido_centavos'])
        self.assertEqual(self.b.mes('2026-12')['total_integral_centavos'],antes['total_integral_centavos'])
        dest=self.b.raiz.parent/'restaurada';restaurar(self.b.backup()['arquivo'],dest)
        self.assertEqual(Base(dest,self.b.backups).acertos(),self.b.acertos())
    def test_quitar_todos_preserva_direcao_e_bloqueia_previa_vencida(self):
        pagar=self.acerto('c','Pessoa',4500)
        pagar['dados']['sentido']='a_pagar'
        self.b.aplicar(self.lote(self.acerto('a','Pessoa',5334,cobranca='jantar'),
                                self.acerto('b','Pessoa',1000),pagar))
        aplicar(self.b,self.pagar(2000)['lote'])
        pedido=dict(operacao='liquidar_todos',pessoa='Pessoa',sentido='a_receber',
                    versoes={'a':2,'b':1},data='2026-11-16',motivo='Quitação integral')
        previa=preparar(self.b,pedido)
        self.assertEqual(sorted(x['depois']['valor_centavos'] for x in previa['previa']),[1000,3334])
        self.b.aplicar(dict(id='outro',registros=[self.acerto('d','Outra pessoa',100)]))
        with self.assertRaises(ValueError):
            aplicar(self.b,previa['lote'],revisao=previa['revisao'])
        nova=preparar(self.b,pedido)
        aplicar(self.b,nova['lote'],revisao=nova['revisao'])
        self.assertFalse(aplicar(self.b,nova['lote'],revisao=nova['revisao'])['reaplicado'])
        saldos={x['id']:x['restante_centavos'] for x in self.b.acertos()['registros']}
        self.assertEqual(saldos,{'a':0,'b':0,'c':4500,'d':100})

    def test_corrigir_cancelar_e_reabrir_quitacao(self):
        self.inicial();aplicar(self.b,self.pagar(5334)['lote'])
        a=self.b.acertos()['registros'][0];m=a['liquidacoes'][0]
        q=dict(operacao='editar',id=m['id'],versao=m['versao'],patch={'valor_centavos':1000},motivo='Correção de comprovante')
        aplicar(self.b,preparar(self.b,q)['lote']);a=self.b.acertos()['registros'][0]
        self.assertEqual(a['restante_centavos'],4334)
        q.update(versao=2,patch={'anulado':True});aplicar(self.b,preparar(self.b,q)['lote'])
        self.assertEqual(self.b.acertos()['registros'][0]['restante_centavos'],5334)
    def test_excesso_negativo_float_e_conflito(self):
        self.inicial()
        for v in (5335,0,-1,2.5,True):
            with self.assertRaises((ValueError,TypeError)):self.pagar(v)
        p=self.pagar(2000);outro=self.pagar(3000);aplicar(self.b,p['lote'])
        with self.assertRaises(ValueError):aplicar(self.b,outro['lote'])
        self.assertEqual(self.b.acertos()['registros'][0]['restante_centavos'],3334)
    def test_backup_falho_nao_grava_e_patch_preserva(self):
        self.inicial();p=self.pagar(1000);antes=self.b.exportar()
        with patch.object(self.b,'_backup',side_effect=OSError('Disco indisponível')):
            with self.assertRaises(OSError):aplicar(self.b,p['lote'])
        self.assertEqual(self.b.exportar(),antes)
        q=dict(operacao='editar',id='jantar',versao=1,patch={'descricao':'Descrição corrigida'},motivo='Nome identificado')
        aplicar(self.b,preparar(self.b,q)['lote'])
        x=self.b.exportar()['registros']['jantar']['dados']
        self.assertEqual(x['pessoal_centavos'],10833);self.assertEqual(x['vencimento'],'2026-12-09')
        self.assertEqual(consultar(self.b,'2026-12')['meses'][0]['total_conhecido_centavos'],10833)
    def test_consulta_e_simulacao_reutilizam_leitura_verificada(self):
        self.inicial()
        with patch.object(self.b,'exportar',wraps=self.b.exportar) as leitura:
            consulta=consultar(self.b,'2026-12')
            self.assertEqual(len(consulta['meses']),12)
            self.assertEqual(consulta['acertos']['registros'][0]['restante_centavos'],5334)
            leitura.assert_called_once_with()
        with patch.object(self.b,'exportar',wraps=self.b.exportar) as leitura:
            cenario={'nome':'Teste','inicio':'2026-12','alteracoes':[],'adicoes':[]}
            resultado=planejamento(self.b,{'acao':'simular','cenario':cenario})
            self.assertEqual(len(resultado['meses']),12)
            self.assertEqual(resultado['acumulado']['diferenca']['pessoal'],0)
            leitura.assert_called_once_with()

    def test_quitacao_legada_sem_data_inventada(self):
        a=self.acerto('a','Pessoa',5334,cobranca='jantar');a['dados']['situacao']='acertado';self.b.aplicar(self.lote(a))
        r=self.b.acertos()['registros'][0];self.assertEqual(r['liquidado_centavos'],5334)
        self.assertEqual(r['liquidacoes'],[]);self.assertNotIn('data',r)

    def test_edicao_documentada_vira_declaracao(self):
        documento=self.b.raiz/'recibo.txt';documento.write_text('Recibo sintético')
        fonte={'id':'doc','tipo':'fonte','dados':{'natureza':'documento','data':'2026-11-14','arquivo':'recibo.txt','sha256':hashfile(documento)}}
        c=copy.deepcopy(self.cobranca);c['dados']['evidencia']='documentada';c['dados']['origens']=[{'fonte':'doc','localizador':'recibo sintético'}]
        self.b.aplicar({'id':'documentado','registros':[self.fonte,fonte,c]},self.b.raiz)
        p=preparar(self.b,dict(operacao='editar',id='jantar',versao=1,patch={'valor_centavos':30000},motivo='Correção declarada'))
        aplicar(self.b,p['lote'])
        self.assertEqual(self.b.exportar()['registros']['jantar']['dados']['evidencia'],'informada')

    def test_contexto_da_responsabilidade_nas_fases(self):
        contrato={'id':'assinatura','tipo':'compromisso','dados':{'descricao':'Assinatura teste','inicio':'2026-12-09','periodicidade_meses':1,'fases':[{'desde':'2026-12-09','valor_centavos':1000,'pessoal_centavos':1000,'moeda':'BRL'}],'origens':self.origens,'contexto':'Pessoal','origens_contexto':self.origens}}
        self.b.aplicar({'id':'fase-inicial','registros':[self.fonte,contrato]})
        fases=copy.deepcopy(contrato['dados']['fases']);fases.append(dict(fases[0],desde='2027-01-09',valor_centavos=1200,pessoal_centavos=1200))
        p=preparar(self.b,dict(operacao='editar',id='assinatura',versao=1,patch={'fases':fases},motivo='Novo preço pessoal'))
        aplicar(self.b,p['lote'])
        x=self.b.exportar()['registros']['assinatura']['dados']
        self.assertEqual(len(x['origens_contexto']),2)
        janeiro=consultar(self.b,'2027-01')['meses'][0]
        self.assertEqual(janeiro['total_conhecido_centavos'],0)
        self.assertEqual(janeiro['total_planejado_conhecido_centavos'],1200)
        self.assertEqual(self.b.mes('2026-12')['previsoes_mes_e_tres_seguintes'][0]['pessoal_centavos'],1000)

    def test_editar_data_nao_promove_evidencia_pendente(self):
        c=copy.deepcopy(self.cobranca);c['dados']['evidencia']='pendente'
        self.b.aplicar({'id':'pendente','registros':[self.fonte,c]})
        p=preparar(self.b,dict(operacao='editar',id='jantar',versao=1,patch={'data':'2026-11-13'},motivo='Data corrigida'))
        aplicar(self.b,p['lote'])
        self.assertEqual(self.b.exportar()['registros']['jantar']['dados']['evidencia'],'pendente')
        self.assertEqual(self.b.mes('2026-12')['total_conhecido_centavos'],0)

    def test_falha_auxiliar_destacada_sem_ocultar_commit(self):
        from pathlib import Path
        self.inicial(); lote=self.pagar(1000)['lote']
        abrir=Path.open
        def abrir_sem_estado(p,*args,**kwargs):
            if p.name=='ESTADO.md' and args and args[0]=='a':
                raise OSError('Falha sintética no resumo de continuidade')
            return abrir(p,*args,**kwargs)
        with patch.object(Path,'open',abrir_sem_estado):
            resultado=aplicar(self.b,lote)
        self.assertTrue(resultado['aplicado'])
        self.assertEqual(len(resultado['avisos_operacao']),1)
        self.assertIn('Falha sintética',resultado['avisos_operacao'][0])
        self.assertFalse(any('Falha sintética' in a for a in resultado['avisos']))
        self.assertEqual(self.b.acertos()['registros'][0]['restante_centavos'],4334)
