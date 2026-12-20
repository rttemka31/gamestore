"""Запуск сайта одной командой: uv run manage.py serve [адрес:порт]

При разработке (DJANGO_DEBUG=1) это обычный runserver с автоперезапуском после правок.
При публичном запуске (DJANGO_DEBUG=0) статика собирается в staticfiles/ (имена с хэшем и сжатые копии),
а сайт отдаёт waitress — многопоточный сервер для настоящей работы, который работает и на Windows.
"""
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.core.wsgi import get_wsgi_application

DEFAULT_ADDRPORT = '127.0.0.1:8000'


class Command(BaseCommand):
    help = 'Запустить сайт: runserver при разработке, waitress при публичном запуске (DJANGO_DEBUG=0)'

    def add_arguments(self, parser):
        parser.add_argument('addrport', nargs='?', default=DEFAULT_ADDRPORT,
                            help=f'Адрес и порт, по умолчанию {DEFAULT_ADDRPORT}')
        parser.add_argument('--threads', type=int, default=8,
                            help='Сколько запросов waitress обрабатывает одновременно')

    def handle(self, *args, addrport, threads, **options):
        if settings.DEBUG:
            call_command('runserver', addrport)
            return

        host, _, port = addrport.rpartition(':')
        if not port.isdigit():
            raise CommandError('Адрес нужен в виде «127.0.0.1:8000» или просто порт: «8000».')
        host = host or '127.0.0.1'

        from waitress import serve

        self.stdout.write('Сборка статики…')
        call_command('collectstatic', interactive=False, verbosity=0)
        self.stdout.write(self.style.SUCCESS(
            f'GameStore работает: http://{host}:{port}/ (waitress, потоков: {threads}). Остановить — Ctrl+C.'
        ))
        serve(
            get_wsgi_application(), host=host, port=int(port), threads=threads,
            # Cloudflare Tunnel подключается с этого же компьютера: ему верим заголовок X-Forwarded-Proto,
            # чтобы сайт знал, что открыт по HTTPS (иначе SECURE_SSL_REDIRECT зациклит переадресацию)
            trusted_proxy='127.0.0.1', trusted_proxy_headers={'x-forwarded-proto'},
        )
