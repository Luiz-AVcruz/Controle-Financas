"""Renda e destinação permanecem separadas de gastos, aportes e acertos."""
import json
from datetime import date, timedelta
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from app_bridge import aplicar, consultar, preparar
from nucleo import Base, restaurar


class RendaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        raiz = Path(self.tmp.name) / 'base'
        raiz.mkdir()
        self.b = Base(raiz, raiz.parent / 'backups')
        self.b.iniciar()
        self.hoje = date.today()

    def salvar(self, **pedido):
        previa = preparar(self.b, pedido)
        resultado = aplicar(self.b, previa['lote'])
        self.assertTrue(resultado['aplicado'])
        return previa

    def categoria(self, nome, pai_id=None):
        pedido = dict(operacao='criar_categoria', nome=nome)
        if pai_id:
            pedido['pai_id'] = pai_id
        lote = self.salvar(**pedido)['lote']
        return next(x['id'] for x in lote['registros'] if x['tipo'] == 'categoria')

    def cli(self, comando, mes):
        raiz = Path(__file__).resolve().parents[1]
        resultado = subprocess.run(
            [sys.executable, str(raiz / 'financeiro.py'), '--raiz', str(self.b.raiz),
             '--backups', str(self.b.backups), comando, mes],
            capture_output=True, text=True)
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        return json.loads(resultado.stdout)

    def test_cadastro_edicao_anulacao_origem_auditoria_e_restauracao(self):
        previa = self.salvar(operacao='criar_renda', descricao='Pagamento sintético',
                             data='2026-11-20', valor_centavos=250000)
        rid = next(x['id'] for x in previa['lote']['registros'] if x['tipo'] == 'renda')
        registro = self.b.exportar()['registros'][rid]
        self.assertEqual(registro['versao'], 1)
        self.assertTrue(registro['dados']['origens'])
        fonte = registro['dados']['origens'][0]['fonte']
        self.assertEqual(self.b.exportar()['registros'][fonte]['tipo'], 'fonte')
        self.assertTrue(self.b.exportar()['auditoria'])

        atualizada = preparar(self.b, dict(operacao='editar', id=rid, versao=1,
            patch={'valor_centavos': 260000}, motivo='Ajuste sintético'))
        aplicar(self.b, atualizada['lote'])
        self.assertEqual(self.b.exportar()['registros'][rid]['versao'], 2)
        self.assertTrue(any(a.get('motivo') == 'Ajuste sintético'
                            for a in self.b.exportar()['auditoria']))
        self.assertEqual(consultar(self.b, '2026-11')['renda']['total_centavos'], 260000)
        with self.assertRaises(ValueError):
            preparar(self.b, dict(operacao='editar', id=rid, versao=1,
                patch={'descricao': 'Versão antiga'}, motivo='Teste de versão obsoleta'))

        anulacao = preparar(self.b, dict(operacao='anular', id=rid, versao=2,
            motivo='Anulação sintética'))
        aplicar(self.b, anulacao['lote'])
        self.assertIsNone(consultar(self.b, '2026-11')['renda']['total_centavos'])
        self.assertTrue(self.b.exportar()['registros'][rid]['dados']['anulado'])
        backup = self.b.backup()['arquivo']
        restaurado = self.b.raiz.parent / 'restaurada'
        restaurar(backup, restaurado)
        self.assertEqual(Base(restaurado, self.b.backups).renda('2026-11'), self.b.renda('2026-11'))

    def test_metas_categorias_subcategorias_e_sobreposicoes(self):
        pai = self.categoria('Casa')
        filha = self.categoria('Internet', pai)
        irma = self.categoria('Energia', pai)
        self.salvar(operacao='criar_meta_destinacao', descricao='Meta Internet', mes='2026-12',
                    valor_centavos=5000, natureza='prioridade', categoria_id=filha)
        self.salvar(operacao='criar_meta_destinacao', descricao='Meta Energia', mes='2026-12',
                    valor_centavos=3000, natureza='prioridade', categoria_id=irma)
        meta_invest = self.salvar(operacao='criar_meta_destinacao', descricao='Nome ignorado',
                    mes='2026-12', valor_centavos=10000, natureza='investimento')['lote']
        self.assertEqual(next(x['dados']['descricao'] for x in meta_invest['registros']
                              if x['tipo'] == 'meta_destinacao'), 'Investimentos')

        for categoria in (filha, pai):
            with self.assertRaises(ValueError):
                preparar(self.b, dict(operacao='criar_meta_destinacao', descricao='Sobreposta',
                    mes='2026-12', valor_centavos=100, natureza='prioridade', categoria_id=categoria))
        with self.assertRaises(ValueError):
            preparar(self.b, dict(operacao='criar_meta_destinacao', descricao='Outro investimento',
                mes='2026-12', valor_centavos=100, natureza='investimento'))
        # Meses diferentes e categorias irmãs não se sobrepõem.
        self.salvar(operacao='criar_meta_destinacao', descricao='Internet próxima', mes='2027-01',
                    valor_centavos=5000, natureza='prioridade', categoria_id=filha)
        self.salvar(operacao='criar_meta_destinacao', descricao='Outra categoria', mes='2026-12',
                    valor_centavos=100, natureza='prioridade', categoria_id=self.categoria('Água'))
        meta_id = next(x['id'] for x in meta_invest['registros'] if x['tipo'] == 'meta_destinacao')
        with self.assertRaises(ValueError):
            preparar(self.b, dict(operacao='editar', id=meta_id, versao=1,
                patch={'natureza': 'prioridade'}, motivo='Natureza imutável'))

    def test_consulta_e_cli_em_paridade_com_aportes_e_metas_futuras_sem_renda(self):
        pai = self.categoria('Educação')
        filha = self.categoria('Idiomas', pai)
        self.salvar(operacao='criar_meta_destinacao', descricao='Curso', mes='2027-01',
                    valor_centavos=20000, natureza='prioridade', categoria_id=filha)
        self.salvar(operacao='criar_aporte', descricao='Aporte sintético', data='2026-11-20',
                    valor_centavos=5000)

        renda = consultar(self.b, '2027-01')['renda']
        dest = consultar(self.b, '2027-01')['destinacao']
        self.assertEqual(renda, {'mes': '2027-01', 'total_centavos': None, 'registros': []})
        self.assertEqual((dest['total_metas_centavos'], dest['total_aportes_centavos'],
                          dest['meta_investimento_centavos'], dest['diferenca_renda_metas_centavos']),
                         (20000, 0, None, None))
        meta = dest['metas'][0]
        self.assertEqual((meta['categoria_id'], meta['categoria_nome'], meta['lancado_centavos'],
                          meta['previsto_centavos']), (filha, 'Idiomas', None, None))
        self.assertEqual(self.cli('renda', '2027-01'), renda)
        self.assertEqual(self.cli('destinacao', '2027-01'), dest)
        novembro = self.cli('destinacao', '2026-11')
        self.assertEqual(novembro['total_aportes_centavos'], 5000)
        self.assertEqual(novembro['aportes'][0]['valor_centavos'], 5000)
        amanha = (self.hoje + timedelta(days=1)).isoformat()
        for operacao in ('criar_renda', 'criar_aporte'):
            with self.assertRaises(ValueError):
                preparar(self.b, dict(operacao=operacao, descricao='Valor futuro',
                    data=amanha, valor_centavos=100))

    def test_renda_ignora_gastos_estorno_parte_desconhecida_acerto_saldo_e_previsao(self):
        categoria = self.categoria('Formação')
        subcategoria = self.categoria('Cursos', categoria)
        hoje = self.hoje.isoformat()
        mes = hoje[:7]
        self.salvar(operacao='criar_renda', descricao='Renda confirmada', data=hoje,
                    valor_centavos=100000)
        self.salvar(operacao='criar_despesa', descricao='Gasto com parte desconhecida',
                    data=hoje, meio='direto', valor_centavos=9000, pessoal_centavos=None,
                    categoria_id=categoria)
        self.salvar(operacao='criar_ajuste', descricao='Estorno desconhecido', data=hoje,
                    meio='direto', natureza='estorno', valor_centavos=1000,
                    pessoal_centavos=None)
        conhecido = self.salvar(operacao='criar_despesa', descricao='Gasto conhecido', data=hoje,
                    meio='direto', valor_centavos=3000, pessoal_centavos=3000,
                    categoria_id=subcategoria)['lote']
        cobranca_id = next(x['id'] for x in conhecido['registros'] if x['tipo'] == 'cobranca')
        self.salvar(operacao='criar_ajuste', descricao='Estorno conhecido', data=hoje,
                    meio='direto', natureza='estorno', valor_centavos=1000,
                    pessoal_centavos=1000, cobranca=cobranca_id)
        acerto = self.salvar(operacao='criar_acerto', descricao='Saldo declarado separado', pessoa='Pessoa',
                    valor_centavos=4000, sentido='a_receber')['lote']
        acerto_id = next(x['id'] for x in acerto['registros'] if x['tipo'] == 'acerto')
        self.salvar(operacao='liquidar', id=acerto_id, versao=1, data=hoje,
                    valor_centavos=4000, motivo='Recebimento sintético confirmado')
        self.salvar(operacao='criar_posicao', descricao='Saldo bancário sintético', data=hoje,
                    ativos=[{'nome': 'Conta', 'valor_centavos': 12000}])
        compromisso = self.salvar(operacao='criar_compromisso', descricao='Previsão de curso',
                    inicio=(self.hoje + timedelta(days=2)).isoformat(), periodicidade_meses=1, valor_centavos=2000,
                    pessoal_centavos=2000, categoria_id=subcategoria)['lote']
        self.assertTrue(any(x['tipo'] == 'compromisso' for x in compromisso['registros']))
        self.salvar(operacao='criar_aporte', descricao='Aporte sintético', data=hoje,
                    valor_centavos=700)
        self.salvar(operacao='criar_meta_destinacao', descricao='Formação', mes=mes,
                    valor_centavos=5000, natureza='prioridade', categoria_id=categoria)

        resultado = consultar(self.b, mes)
        self.assertEqual(resultado['renda']['total_centavos'], 100000)
        self.assertEqual([x['valor_centavos'] for x in resultado['renda']['registros']], [100000])
        self.assertEqual(resultado['destinacao']['total_aportes_centavos'], 700)
        self.assertEqual(resultado['destinacao']['metas'][0]['lancado_centavos'], 2000)
        self.assertEqual(resultado['destinacao']['metas'][0]['previsto_centavos'], 2000)
        analise = next(a for a in resultado['analises'] if a['mes'] == mes)
        self.assertEqual((analise['realizado_centavos'], analise['previsto_centavos']), (2000, 2000))
        self.assertEqual(resultado['acertos']['registros'][0]['valor_centavos'], 4000)
        self.assertEqual(self.b.renda(mes)['total_centavos'], 100000)


if __name__ == '__main__':
    unittest.main()
