"""Posições patrimoniais sintéticas não criam receitas/despesas nem somam fotografias."""
import copy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from nucleo import Base, restaurar


class PosicaoTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name);(p/'base').mkdir();self.b=Base(p/'base',p/'backups');self.b.iniciar()
        o=[{'fonte':'fala','localizador':'declaração sintética'}]
        self.pos={'id':'foto','tipo':'posicao','dados':{'descricao':'Saldos sintéticos separados','data':'2026-11-15','ativos':[{'nome':'Conta','valor_centavos':12500},{'nome':'Reserva','valor_centavos':20000},{'nome':'Carteira','valor_centavos':30000}],'fatura':'fatura','fatura_informada_centavos':10001,'fatura_documental_centavos':10000,'origens':o,'observacao':'Valores fictícios independentes, sem sobreposição; liquidez não presumida.'}}
        self.base=[{'id':'fala','tipo':'fonte','dados':{'natureza':'declaracao','data':'2026-11-15','texto':'Exemplo fictício.'}},
                   {'id':'gasto','tipo':'cobranca','dados':{'descricao':'Curso sintético','data':'2026-11-10','vencimento':'2026-12-09','meio':'cartao','moeda':'BRL','valor_centavos':10000,'pessoal_centavos':7000,'contexto':'Rateio fictício','origens_contexto':o,'origens':o,'evidencia':'informada'}},
                   {'id':'fatura','tipo':'fatura','dados':{'descricao':'Fatura sintética','vencimento':'2026-12-09','total_centavos':10000,'componentes':[{'registro':'gasto'}],'origens':o}}]
        self.b.aplicar({'id':'base','registros':self.base})

    def test_saldos_nao_criam_gasto_e_centavo_nao_e_atribuido(self):
        antes=self.b.mes('2026-12');acertos=self.b.acertos()
        self.b.aplicar({'id':'foto','registros':[self.pos]})
        r=self.b.posicao('foto')
        self.assertEqual((r['total_ativos_centavos'],r['ativos_menos_fatura_informada_centavos'],r['diferenca_fatura_centavos']),(62500,52499,1))
        depois=self.b.mes('2026-12')
        for k in ('total_conhecido_centavos','total_integral_centavos','terceiros_centavos'):self.assertEqual(antes[k],depois[k])
        self.assertEqual(len(depois['saldos_informados']),1)
        self.assertEqual(self.b.acertos(),acertos)
        self.assertTrue(self.b.verificar()['integridade'])

    def test_duas_fotografias_nao_sao_somadas(self):
        outra=copy.deepcopy(self.pos);outra['id']='foto2';outra['dados']['data']='2026-11-16';outra['dados']['ativos'][0]['valor_centavos']=100
        self.b.aplicar({'id':'duas','registros':[self.pos,outra]})
        self.assertEqual(self.b.posicao('foto')['total_ativos_centavos'],62500)
        self.assertEqual(self.b.posicao('foto2')['total_ativos_centavos'],50100)
        with self.assertRaises(ValueError):self.b.posicao('inexistente')

    def test_saldo_invalido_duplicado_ou_fatura_sem_referencia_rejeitado(self):
        for v in (-1,1.1,True):
            p=copy.deepcopy(self.pos);p['dados']['ativos'][0]['valor_centavos']=v
            with self.assertRaises(ValueError):self.b.preparar({'id':'invalido','registros':[p]})
        p=copy.deepcopy(self.pos);p['dados']['ativos'].append({'nome':' CONTA ','valor_centavos':1})
        with self.assertRaises(ValueError):self.b.preparar({'id':'duplicado','registros':[p]})
        p=copy.deepcopy(self.pos);p['dados']['fatura']='inexistente'
        with self.assertRaises(ValueError):self.b.preparar({'id':'referencia','registros':[p]})

    def test_base_documental_da_fotografia_nao_muda_com_fatura_posterior(self):
        self.b.aplicar({'id':'foto','registros':[self.pos]})
        antes=self.b.posicao('foto')
        f=copy.deepcopy(self.base[-1]);f.update(versao_esperada=1,motivo='Fotografia documental posterior de teste');f['dados']['total_centavos']=10050
        self.b.aplicar({'id':'nova-fatura','registros':[f]})
        self.assertEqual(self.b.posicao('foto'),antes)
        arc=self.b.backup()['arquivo'];dest=self.b.raiz.parent/'restaurada';restaurar(arc,dest)
        self.assertEqual(Base(dest,self.b.backups).posicao('foto'),antes)

    def test_cli_markdown(self):
        self.b.aplicar({'id':'foto','registros':[self.pos]})
        cli=Path(__file__).resolve().parents[1]/'financeiro.py'
        r=subprocess.run([sys.executable,str(cli),'--raiz',str(self.b.raiz),'--backups',str(self.b.backups),'posicao','foto','--markdown'],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn('R$ 625,00',r.stdout)
        self.assertIn('R$ 524,99',r.stdout)
        self.assertIn('R$ 0,01',r.stdout)
