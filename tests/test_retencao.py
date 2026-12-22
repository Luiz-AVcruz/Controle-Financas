import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backups import excedentes
from nucleo import Base, restaurar


class RetencaoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)

    def test_periodos_e_separacao(self):
        agora = dt.datetime(2026, 12, 15, 12)
        def copia(dias, minuto):
            data = agora - dt.timedelta(days=dias, minutes=minuto)
            arquivo = self.pasta / f"auto-a-{data:%Y%m%d-%H%M%S-%f}-{'a'*32}.tar.gz"
            arquivo.touch()
            return arquivo

        hoje = [copia(0, n) for n in range(21)]
        ontem = [copia(1, n) for n in range(2)]
        outubro = [copia(n, 0) for n in (50, 60)]
        copia(80, 0)
        copia(-1, 0)
        for nome in ('manual.tar.gz', 'auto-a-invalido.tar.gz', ontem[1].name.replace('auto-a-', 'auto-b-')):
            (self.pasta/nome).touch()
        link = self.pasta / ontem[1].name.replace('aaaa', 'bbbb')
        link.symlink_to(ontem[1])
        self.assertEqual(set(excedentes(self.pasta, 'auto-a-', agora)), {hoje[-1], ontem[-1], outubro[-1]})

    def test_limpeza_somente_depois_da_prova(self):
        base = Base(self.pasta/'base', self.pasta/'backups')
        base.raiz.mkdir()
        base.iniciar()
        manual = Path(base.backup()['arquivo'])
        for n in range(20):
            lote = dict(id=str(n), registros=[dict(id=str(n), tipo='pendencia',
                        dados=dict(descricao='Teste', resolvida=True))])
            base.preparar(lote)
            base.aplicar(lote)
        anteriores = set(base.backups.iterdir())
        with patch('backups.restaurar', side_effect=ValueError('falha na prova')):
            with self.assertRaisesRegex(ValueError, 'falha na prova'):
                base._backup()
        self.assertEqual(set(base.backups.iterdir()), anteriores)
        nova = base._backup()
        self.assertEqual(len(list(base.backups.glob('auto-*.tar.gz'))), 20)
        self.assertTrue(manual.is_file())
        restaurar(nova, self.pasta/'restaurada', exigir_base=True)
        self.assertEqual(Base(self.pasta/'restaurada', base.backups).exportar(), base.exportar())

    def test_historico_mostra_correcao_e_preserva_original(self):
        base = Base(self.pasta/'base', self.pasta/'backups')
        base.raiz.mkdir()
        base.iniciar()
        item = dict(id='p', tipo='pendencia', dados=dict(descricao='Teste', resolvida=False))
        for i in range(2):
            lote = dict(id=str(i), registros=[item])
            base.preparar(lote)
            base.aplicar(lote)
            item.update(versao_esperada=1, motivo='Conferido')
            item['dados']['resolvida'] = True
        atual, original = base.historico()
        self.assertEqual(atual['antes'], original['depois'])
        self.assertEqual(atual['motivo'], 'Conferido')
        self.assertTrue(atual['depois']['resolvida'])
        self.assertIsNone(original['antes'])
