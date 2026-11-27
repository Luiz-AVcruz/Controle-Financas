"""Pacotes pré-pagos e mensalidades não são cobranças duplicadas."""
import copy
from pathlib import Path
import tempfile
import unittest
from nucleo import Base, restaurar


class AulasTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name);(p/'base').mkdir();self.b=Base(p/'base',p/'backups');self.b.iniciar()
        self.fonte={'id':'f','tipo':'fonte','dados':{'natureza':'declaracao','data':'2026-11-15','texto':'Exemplo fictício de créditos de aulas.'}}
        self.a={'id':'a','tipo':'aulas','dados':{'professor':'Professor A','data':'2026-11-15','saldo_aulas':5,'precisao':'estimado','origens':[{'fonte':'f','localizador':'exemplo'}],'contexto':'Saldo aproximado já pago; regularidade futura planejada.','mensalidade_centavos':40000,'pagamento_centavos':40000,'pagamento_mes':'2026-11','retoma_pagamento_mes':'2027-01','meses_sem_mensalidade':['2026-12']}}

    def test_dezembro_sem_nova_mensalidade_janeiro_com_previsao_sem_consumir_saldo(self):
        self.b.aplicar({'id':'iniciar','registros':[self.fonte,self.a]})
        self.assertEqual(self.b.mes('2026-12')['planos_aulas_mes'],[])
        janeiro=self.b.mes('2027-01')
        self.assertEqual(janeiro['planos_aulas_mes'][0]['valor_centavos'],40000)
        self.assertTrue(janeiro['planos_aulas_mes'][0]['dia_nao_informado'])
        self.assertEqual(janeiro['total_conhecido_centavos'],0)
        self.b.mes('2027-04')
        self.assertEqual(self.b.aulas()['professores'][0]['saldo_aulas'],5)

    def test_pacote_nao_e_mensalidade_e_pagamento_extra_nao_duplica_gasto(self):
        a=copy.deepcopy(self.a);a['dados']={'professor':'Professor B','data':'2026-11-15','saldo_aulas':6,'precisao':'confirmado','total_aulas':10,'realizadas':4,'valor_pacote_centavos':50000,'pagamento_centavos':65000,'extras_anteriores_centavos':15000,'origens':[{'fonte':'f','localizador':'declaração sintética'}],'contexto':'Pacote, não mensalidade.'}
        self.b.aplicar({'id':'pacote','registros':[self.fonte,a]})
        for mes in ('2026-09','2026-11','2026-12','2027-01'):
            r=self.b.mes(mes);self.assertEqual(r['total_conhecido_centavos'],0);self.assertEqual(r['planos_aulas_mes'],[])
        snapshot=self.b.aulas();dest=self.b.raiz.parent/'restaurada';restaurar(self.b.backup()['arquivo'],dest)
        self.assertEqual(Base(dest,self.b.backups).aulas(),snapshot)

    def test_rejeita_saldo_incoerente_e_pagamento_que_nao_fecha(self):
        for extra in ({'total_aulas':10,'realizadas':4,'saldo_aulas':5}, {'valor_pacote_centavos':50000,'extras_anteriores_centavos':15000,'pagamento_centavos':64000}):
            a=copy.deepcopy(self.a);a['dados'].update(extra)
            with self.assertRaises(ValueError):self.b.preparar({'id':'invalido','registros':[self.fonte,a]})
        self.assertEqual(self.b.exportar()['registros'],{})

    def test_atualizar_saldo_preserva_historico_e_precisao(self):
        self.b.aplicar({'id':'inicial','registros':[self.fonte,self.a]})
        a=copy.deepcopy(self.a);a.update(versao_esperada=1,motivo='Conferido com professor');a['dados'].update(saldo_aulas=4,precisao='confirmado')
        self.b.aplicar({'id':'correcao','registros':[a]})
        self.assertEqual(self.b.aulas()['professores'][0]['saldo_aulas'],4)
        self.assertTrue(self.b.verificar()['integridade'])

    def test_saldo_duplicado_por_professor_nao_duplica_projecao(self):
        a=copy.deepcopy(self.a);a['id']='outro';a['dados']['professor']=' PROFESSOR A '
        with self.assertRaises(ValueError):self.b.preparar({'id':'duplicado','registros':[self.fonte,self.a,a]})

    def test_plano_nao_pago_impede_completude_e_pago_nao_aparece_duas_vezes(self):
        cobertura={'id':'c','tipo':'cobertura','dados':{'mes':'2027-01','completa':True,'observacao':'Cobertura de teste'}}
        self.b.aplicar({'id':'plano','registros':[self.fonte,self.a,cobertura]})
        self.assertFalse(self.b.mes('2027-01')['levantamento_completo_declarado'])
        a=copy.deepcopy(self.a);a.update(versao_esperada=1,motivo='Pagamento confirmado em janeiro');a['dados']['pagamento_mes']='2027-01'
        self.b.aplicar({'id':'pago','registros':[a]})
        self.assertEqual(self.b.mes('2027-01')['planos_aulas_mes'],[])
