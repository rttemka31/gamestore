"""Команды manage.py: копия базы перед миграцией."""
import io
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase

from ..management.commands import backup_db


class BackupDbTests(SimpleTestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # Настоящую базу не трогаем: копируем маленькую базу из временной папки
        self.source = self.tmp / 'db.sqlite3'
        with closing(sqlite3.connect(self.source)) as db:
            db.execute('CREATE TABLE game (title TEXT)')
            db.execute("INSERT INTO game VALUES ('Terraria')")
            db.commit()
        self.backups = self.tmp / 'backups'
        for patcher in (mock.patch.object(backup_db, 'BACKUP_DIR', self.backups),
                        mock.patch.dict(settings.DATABASES['default'], {'NAME': self.source})):
            patcher.start()
            self.addCleanup(patcher.stop)
        # Сообщение команды печатает путь относительно BASE_DIR — временная папка лежит вне проекта
        base = mock.patch.object(settings, 'BASE_DIR', self.tmp)
        base.start()
        self.addCleanup(base.stop)

    def run_command(self, *args):
        call_command('backup_db', *args, stdout=io.StringIO())

    def test_name_is_next_migration(self):
        migrations = Path(__file__).resolve().parent.parent / 'migrations'
        last = max(int(f.name[:4]) for f in migrations.glob('[0-9][0-9][0-9][0-9]_*.py'))
        self.assertEqual(backup_db.next_migration_label(), f'{last + 1:04d}')

        self.run_command()
        copy = self.backups / f'db.backup-before-{last + 1:04d}.sqlite3'
        self.assertTrue(copy.exists())
        with closing(sqlite3.connect(copy)) as db:
            self.assertEqual(db.execute('SELECT title FROM game').fetchall(), [('Terraria',)])

    def test_existing_copy_is_kept(self):
        self.run_command('steam')
        self.run_command('steam')
        names = sorted(p.name for p in self.backups.iterdir())
        self.assertEqual(names, ['db.backup-before-steam-2.sqlite3', 'db.backup-before-steam.sqlite3'])

    def test_bad_label(self):
        with self.assertRaises(CommandError):
            self.run_command('../outside')
        self.assertFalse(self.backups.exists())
