# GameStore

Интернет-магазин и цифровая платформа видеоигр на Django: каталог, корзина и покупка, библиотека с запуском игр и учётом времени, профили, друзья, отзывы, новости, вход через Google/Discord.

Репозиторий: https://github.com/rttemka31/gamestore (основная ветка `main`, работа идёт в feature-ветках).

## Стек
- Python 3.12, Django 6.1, django-allauth (Google, Discord), Pillow, python-dotenv, WhiteNoise (статика), waitress (публичный запуск)
- SQLite (`db.sqlite3` в корне, в git не попадает)
- Фронтенд — шаблоны Django + чистые CSS/JS, без сборщика и без npm

## Команды
Окружение — через uv (`pyproject.toml` + `uv.lock`, окружение в `.venv\`). После клонирования или правки зависимостей: `uv sync`.
- Сервер: `uv run manage.py runserver`
- Тесты: `uv run manage.py test mfs` (~270 тестов, около 4 минут)
- Миграции: `uv run manage.py makemigrations mfs` → `uv run manage.py backup_db` (копия базы в `backups/`) → `uv run manage.py migrate`
- Новая зависимость: `uv add <пакет>` (не через pip). Старая папка `venv\` и `requirements.txt` остались от прежней схемы.

Настройки берутся из `.env` (образец — `example.env`). Для разработки `DJANGO_DEBUG=1`, `DJANGO_HTTPS=0`. Для публичного запуска через Cloudflare Tunnel — `DJANGO_DEBUG=0`, `DJANGO_HTTPS=1` и `uv run manage.py serve` (сборка статики + сервер waitress; подробно в README).

## Структура
- `config/` — настройки, корневые URL, WSGI/ASGI
- `mfs/` — единственное приложение магазина
  - `models.py` — Game/Dlc (общий `BaseMediaProduct`), Genre, Collection, Screenshot, Profile, Friendship, Review, Wishlist, FavoriteGame, Cart, News, UserLibrary и др.
    - у Game два менеджера: `Game.objects` — только опубликованные (витрина, корзина, поиск), `Game.all_objects` — все, включая черновики (основной: админка и связи вроде библиотеки)
  - `admin.py` — админка: у игр поиск, фильтры, правка цены и скидки прямо в списке, действия (скидка до даты, подборка, публикация), загрузка скриншотов пачкой и импорт из Steam
  - `steam_import.py` — импорт игры из Steam по ссылке (API appdetails, цены в гривнах): создаёт черновик с обложкой, шапкой библиотеки (library_hero из IStoreBrowseService/GetItems), иконкой (clienticon через api.steamcmd.net) и до 8 скриншотов
  - `middleware.py` — снятие истёкших скидок и вручение подарков (не чаще раза в минуту)
  - `management/commands/` — `serve` (запуск сайта) и `backup_db` (копия базы перед миграцией)
  - `urls.py` — все адреса сайта (namespace `mfs`)
  - `views/` — по разделам: `store`, `cart`, `library`, `accounts`, `social`, общие помощники в `common`; всё реэкспортируется через `views/__init__.py`
  - `security.py` — ограничение попыток входа и регистраций (через кэш, учитывает `CF-Connecting-IP` за прокси)
  - `signals.py` — создание профиля, удаление старых аватаров и баннеров
  - `templatetags/store_extras.py` — фильтры шаблонов
  - `tests/` — тесты разложены так же, как `views/`; общая база в `tests/base.py`
- `djang/templates/` — `base.html`, `base_mini.html`, `store/`, `users/`, `admin/`; частичные шаблоны начинаются с `_`
  - `base_mini.html` (вход, регистрация, 404) наследует `base.html` и переопределяет блоки `navbar`, `back_link`, `overlays`, `site_js`
  - `_user_menu.html` — меню под ником (общее для обеих баз), в нём же окно «Открыть на телефоне»
  - `admin/` — свои страницы и дополнения админки: `base_site.html`, `index.html` (быстрые ссылки), `stats.html`, `mfs/game/` (импорт из Steam, страницы действий)
- `djang/static/` — `css/style.css` (общие стили и токены в `:root`), отдельные CSS для страниц, `js/`, сезонные темы в `css/event/` и `js/event/`
  - стили, которые нужны только одной странице, — в её файл: `profile.css`, `game.css`, `home.css`, `auth.css`, `news.css`, `catalog.css`, `purchases.css`, `gift-hunt.css`, `404.css` (подключаются блоком `{% block page_css %}` — сразу после `style.css` и до тем) или `cart.css`, `library.css`, `settings.css` (блок `extra_head`, после тем)
  - скрипты страниц — в `js/pages/<страница>.js`; адреса и данные из шаблона передаются data-атрибутами тега `<script>` (`document.currentScript.dataset`), CSRF — из `<meta name="csrf-token">`. Общие: `nav.js` (шапка, меню, окно «На телефоне»), `store.js`
  - `admin_custom.css` — цвета админки через её же переменные (`--body-bg`, `--button-bg` …, обе темы через `light-dark()`); подключается последним, поэтому `!important` не нужен
- `djang/media/` — загруженные файлы (в git не попадают)
- `backups/` — копии базы перед миграциями (`db.backup-before-00NN.sqlite3`)

## Правила проекта
- Комментарии в коде, docstring'и и сообщения коммитов — **на русском** (так принято в проекте).
- Сообщения коммитов: короткое описание сути изменений, без префиксов (`Каталог игр, исправление ошибок и усиление безопасности`).
- Views — функции, не классы. Новые адреса добавлять в `mfs/urls.py`, саму функцию — в подходящий модуль `views/` и экспортировать в `views/__init__.py`.
- Стили: использовать CSS-переменные из `:root` в `style.css` (`--accent`, `--bg-*`, `--text-*` и т.д.), не хардкодить цвета. Следить за контрастом текста (не ниже 4.5:1).
- Перед миграцией, меняющей данные, делать копию базы: `uv run manage.py backup_db` → `backups/db.backup-before-00NN.sqlite3`.
- JS не писать в шаблонах — только в файлах `js/`.
- На витрине брать игры через `Game.objects` (черновики скрыты); `Game.all_objects` — для админки и служебных задач.
- Комментарий шаблона `{# #}` — только в одну строку (многострочный выводится на страницу как текст); длинный — `{% comment %}`.
- На новую функциональность — тесты в соответствующем `mfs/tests/test_*.py` (админка и импорт из Steam — `test_admin.py`, команды — `test_commands.py`).
- После изменений прогонять `uv run manage.py test mfs`.

## На что обратить внимание
- `requirements.txt` сохранён в UTF-16 — при правке сохранить кодировку или согласовать перевод в UTF-8.
- `.env` содержит секреты — не читать и не выводить его содержимое без необходимости, не коммитить.
