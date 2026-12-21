"""Копия базы перед миграцией: uv run manage.py backup_db [метка]

Без метки файл называется по номеру следующей миграции магазина: backups/db.backup-before-0045.sqlite3.
С меткой — backups/db.backup-before-<метка>.sqlite3 (например, перед правкой данных вручную).
Копия снимается через SQLite backup API, поэтому она целая, даже если сайт в это время запущен.
"""
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections

BACKUP_DIR = Path(settings.BASE_DIR) / 'backups'


def next_migration_label():
    """Номер следующей миграции приложения mfs: 0044_… уже есть → «0045»."""
    folder = Path(apps.get_app_config('mfs').path) / 'migrations'
    numbers = [int(m.group(1)) for f in folder.glob('*.py') if (m := re.match(r'(\d{4})_', f.name))]
    return f'{max(numbers, default=0) + 1:04d}'


def free_path(label):
    """Путь для копии; если такая уже есть, рядом с ней — с номером (…-0045-2.sqlite3)."""
    path = BACKUP_DIR / f'db.backup-before-{label}.sqlite3'
    n = 2
    while path.exists():
        path = BACKUP_DIR / f'db.backup-before-{label}-{n}.sqlite3'
        n += 1
    return path


class Command(BaseCommand):
    help = 'Сохранить копию базы в backups/ (по умолчанию — с номером следующей миграции)'

    def add_arguments(self, parser):
        parser.add_argument('label', nargs='?', help='Метка в имени файла вместо номера миграции')

    def handle(self, *args, label, **options):
        db = settings.DATABASES['default']
        if db['ENGINE'] != 'django.db.backends.sqlite3':
            raise CommandError('Команда умеет копировать только базу SQLite.')
        source = Path(db['NAME'])
        if not source.exists():
            raise CommandError(f'Файл базы не найден: {source}')
        if label and not re.fullmatch(r'[\w.-]+', label):
            raise CommandError('Метка — только буквы, цифры, точка, дефис и подчёркивание.')

        BACKUP_DIR.mkdir(exist_ok=True)
        target = free_path(label or next_migration_label())
        connections['default'].close()  # своё соединение Django не держит базу во время копирования
        with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
        size_mb = target.stat().st_size / 1024 / 1024
        self.stdout.write(self.style.SUCCESS(f'Копия базы: {target.relative_to(settings.BASE_DIR)} ({size_mb:.1f} МБ)'))
