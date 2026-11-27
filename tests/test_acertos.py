"""Acertos são obrigações declaradas separadas de despesas/rendas."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from nucleo import Base, restaurar


class AcertosTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name); (p/'base').mkdir(); self.b=Base(p/'base',p/'backups'); self.b.iniciar()
        self.origens=[{'fonte':'fala','localizador':'declaração sintética'}]
        self.fonte={'id':'fala','tipo':'fonte','dados':{'natureza':'declaracao','data':'2026-11-15','texto':'Exemplo sintético, pagamento partilhado.'}}
        self.cobranca={'id':'bar','tipo':'cobranca','dados':{'descricao':'Bar teste','data':'2026-11-14','vencimento':'2026-12-09','meio':'cartao','valor_centavos':29500,'pessoal_centavos':11792,'moeda':'BRL','evidencia':'informada','origens':self.origens,'contexto':'Parte individual após divisão em centavos.','origens_contexto':self.origens}}

    def acerto(self,id_,pessoa,valor,**extra):
        return {'id':id_,'tipo':'acerto','dados':dict(descricao='Acerto sintético '+id_,pessoa=pessoa,valor_centavos=valor,moeda='BRL',situacao='pendente',sentido='a_receber',origens=self.origens,**extra)}

    def lote(self,*itens): return {'id':'lote-teste','registros':[self.fonte,self.cobranca,*itens]}

    def test_divisao_fecha_fatura_e_nao_vira_receita_ou_despesa_dupla(self):
        lote=self.lote(self.acerto('a','Daniel',7292,cobranca='bar'),self.acerto('b','Ulisses',7291,cobranca='bar'),self.acerto('c','Lucas',3125,cobranca='bar'),self.acerto('d','Daniel',4400))
        self.b.aplicar(lote); mes=self.b.mes('2026-12')
        self.assertEqual(mes['total_conhecido_centavos'],11792)
        self.assertEqual(mes['total_integral_centavos'],29500)
        self.assertEqual(mes['terceiros_centavos'],17708)
        pessoas={p['pessoa']:p['a_receber_centavos'] for p in self.b.acertos()['pessoas']}
        self.assertEqual(pessoas,{'Daniel':11692,'Lucas':3125,'Ulisses':7291})
        self.assertFalse(self.b.aplicar(lote)['reaplicado'])
        report=self.b.acertos(); arc=self.b.backup()['arquivo']; dest=self.b.raiz.parent/'restaurada'; restaurar(arc,dest)
        self.assertEqual(Base(dest,self.b.backups).acertos(),report)

    def test_quitar_acerto_nao_muda_custo_pessoal_e_preserva_auditoria(self):
        a=self.acerto('a','Daniel',7292,cobranca='bar'); self.b.aplicar(self.lote(a))
        a=copy.deepcopy(a);a.update(versao_esperada=1,motivo='Recebimento confirmado pelo usuário');a['dados']['situacao']='acertado'
        self.b.aplicar({'id':'quitar','registros':[a]})
        self.assertEqual(self.b.acertos()['pessoas'],[])
        self.assertEqual(self.b.mes('2026-12')['total_conhecido_centavos'],11792)
        self.assertEqual(self.b.exportar()['registros']['a']['versao'],2)
        self.assertTrue(self.b.verificar()['integridade'])

    def test_rateio_excedente_ou_mesma_pessoa_duplicada_rejeitados(self):
        for itens in [(self.acerto('a','Daniel',18000,cobranca='bar'),),
                      (self.acerto('a','Daniel',7292,cobranca='bar'),self.acerto('b',' DANIEL ',100,cobranca='bar'))]:
            with self.assertRaises(ValueError):self.b.preparar(self.lote(*itens))
        self.assertEqual(self.b.exportar()['registros'],{})

    def test_data_antiga_nao_e_inventada_e_a_pagar_e_separado(self):
        self.b.aplicar(self.lote(self.acerto('a','Daniel',4400)))
        self.assertNotIn('data',self.b.acertos()['registros'][0])
        outro=self.acerto('b','Daniel',1200);outro['dados']['sentido']='a_pagar'
        self.b.aplicar({'id':'contrapartida','registros':[outro]})
        p=self.b.acertos()['pessoas'][0]
        self.assertEqual((p['a_receber_centavos'],p['a_pagar_centavos'],p['saldo_a_receber_centavos']),(4400,1200,3200))
        self.assertEqual(self.b.mes('2026-12')['total_conhecido_centavos'],11792)

    def test_acerto_sem_origem_ou_com_referencia_anulada_rejeitado(self):
        a=self.acerto('a','Daniel',4400);a['dados']['origens']=[]
        with self.assertRaises(ValueError): self.b.preparar(self.lote(a))
        self.cobranca['dados']['anulado']=True
        with self.assertRaises(ValueError): self.b.preparar(self.lote(self.acerto('b','Daniel',7292,cobranca='bar')))

    def test_cli_acertos_markdown(self):
        self.b.aplicar(self.lote(self.acerto('a','Daniel',4400)))
        cli=Path(__file__).resolve().parents[1]/'financeiro.py'
        r=subprocess.run([sys.executable,str(cli),'--raiz',str(self.b.raiz),'--backups',str(self.b.backups),'acertos','--markdown'],capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertIn('R$ 44,00',r.stdout)
        self.assertIn('Daniel',r.stdout)
