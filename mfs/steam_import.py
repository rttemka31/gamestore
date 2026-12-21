"""Импорт игры из Steam: по ссылке на страницу игры или её номеру создаёт игру-черновик.

Данные берутся из открытого API магазина Steam (appdetails): цены — в гривнах (cc=ua), тексты — на русском.
Шапка для библиотеки (library_hero) — из списка картинок игры (IStoreBrowseService/GetItems), иконка —
clienticon из данных клиента Steam (их отдаёт api.steamcmd.net). Сами картинки скачиваются только
с серверов Steam. Игра сохраняется черновиком: администратор проверяет поля и публикует её сам.
"""
import html
import json
import re
from datetime import date
from decimal import Decimal
from io import BytesIO
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from django.core.files.base import ContentFile
from django.db import transaction
from django.utils.html import strip_tags
from PIL import Image

from .models import Game, Genre, Screenshot

API_URL = 'https://store.steampowered.com/api/appdetails'
# Картинки игры: у новых игр в их адресах есть хеш (…/apps/292030/2dbca48…/library_hero.jpg),
# поэтому адреса берём из списка картинок в API магазина
ITEMS_URL = 'https://api.steampowered.com/IStoreBrowseService/GetItems/v1/'
ASSET_URL = 'https://shared.akamai.steamstatic.com/store_item_assets/'
# Старый адрес шапки без хеша — если список картинок не пришёл (у старых игр по нему всё ещё есть файл)
HERO_URL = 'https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{app_id}/library_hero.jpg'
# Иконка из клиента Steam (clienticon, .ico до 256×256) есть только в данных самого клиента: API магазина
# её не отдаёт. Её хеш берём у api.steamcmd.net — открытого зеркала этих данных, а файл — с сервера Steam
APPINFO_URL = 'https://api.steamcmd.net/v1/info/{app_id}'
ICON_URL = 'https://cdn.cloudflare.steamstatic.com/steamcommunity/public/images/apps/{app_id}/{file}'
HASH_RE = re.compile(r'[0-9a-f]{40}')
ALLOWED_HOSTS = ('steampowered.com', 'steamstatic.com', 'steamcmd.net')
TIMEOUT = 15  # секунд на один запрос
MAX_JSON_BYTES = 5 * 1024 * 1024
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_SCREENSHOTS = 8
IMAGE_EXTENSIONS = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp', 'GIF': 'gif'}

# Жанры и особенности из Steam, которые на сайте называются иначе (ключи — в нижнем регистре)
GENRE_ALIASES = {
    'экшены': 'экшен',
    'стратегии': 'стратегия',
    'симуляторы': 'симулятор',
    'гонки': 'вождение',
    'многопользовательские игры': 'для нескольких игроков',
    'массовые многопользовательские': 'для нескольких игроков',
    'онлайн-кооператив': 'кооператив',
    'кооператив (локальный и по сети)': 'кооператив',
}
# Пометки Steam о содержимом: 1, 3, 4 — откровенные сцены, 2 — жестокость
CONTENT_GENRES = {1: 'нагота', 2: 'насилие', 3: 'нагота', 4: 'нагота'}

MONTHS = (
    ('янв', 1), ('фев', 2), ('мар', 3), ('апр', 4), ('ма', 5), ('июн', 6),
    ('июл', 7), ('авг', 8), ('сен', 9), ('окт', 10), ('ноя', 11), ('дек', 12),
)
AGE_STEPS = (18, 16, 12, 7, 3)
SIZE_RE = re.compile(
    r'(?:место на диске|жесткий диск|жёсткий диск|накопитель|storage|hard drive)\s*:?\s*(\d+(?:[.,]\d+)?)\s*(гб|gb|мб|mb)',
    re.IGNORECASE,
)


class SteamImportError(Exception):
    """Понятная администратору причина, почему импорт не удался."""


def parse_app_id(text):
    """Номер приложения из ссылки вида store.steampowered.com/app/105600/Terraria/ или из самого номера."""
    text = (text or '').strip()
    if text.isdigit():
        return int(text)
    match = re.search(r'/app/(\d+)', text)
    if match:
        return int(match.group(1))
    raise SteamImportError('Нужна ссылка на страницу игры в Steam (…/app/105600/…) или её номер.')


def _download(url, limit):
    """Скачивает файл с серверов Steam (и данные с api.steamcmd.net); любые другие адреса отклоняются."""
    parts = urlparse(url)
    host = parts.hostname or ''
    if parts.scheme != 'https' or not any(host == h or host.endswith('.' + h) for h in ALLOWED_HOSTS):
        raise SteamImportError(f'Адрес не похож на сервер Steam: {url}')
    request = Request(url, headers={'User-Agent': 'GameStore admin import'})
    with urlopen(request, timeout=TIMEOUT) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise SteamImportError(f'Слишком большой файл: {url}')
    return data


def _json(url):
    """Необязательные данные в JSON или None, если сервер не ответил: без них игра всё равно создаётся."""
    try:
        return json.loads(_download(url, MAX_JSON_BYTES))
    except (OSError, ValueError, SteamImportError):
        return None


def fetch_assets(app_id):
    """Картинки игры из API магазина: {'asset_url_format': …, 'library_hero': …, 'community_icon': …} или {}."""
    query = {
        'ids': [{'appid': app_id}],
        'context': {'language': 'russian', 'country_code': 'UA'},
        'data_request': {'include_assets': True},
    }
    payload = _json(f'{ITEMS_URL}?{urlencode({"input_json": json.dumps(query)})}')
    try:
        assets = payload['response']['store_items'][0]['assets']
    except (TypeError, KeyError, IndexError):
        return {}
    return assets if isinstance(assets, dict) else {}


def asset_url(assets, name):
    """Полный адрес картинки из списка fetch_assets или '', если такой картинки у игры нет."""
    url_format, file = assets.get('asset_url_format'), assets.get(name)
    if not isinstance(url_format, str) or not isinstance(file, str) or not file:
        return ''
    return ASSET_URL + url_format.replace('${FILENAME}', file)


def icon_urls(app_id, assets):
    """Адреса иконки по порядку: clienticon (.ico, до 256×256), затем маленькая community_icon (.jpg, 32×32)."""
    urls = []
    payload = _json(APPINFO_URL.format(app_id=app_id))
    try:
        clienticon = payload['data'][str(app_id)]['common']['clienticon']
    except (TypeError, KeyError):
        clienticon = ''
    for file_hash, extension in ((clienticon, 'ico'), (assets.get('community_icon'), 'jpg')):
        if isinstance(file_hash, str) and HASH_RE.fullmatch(file_hash):
            urls.append(ICON_URL.format(app_id=app_id, file=f'{file_hash}.{extension}'))
    return urls


def fetch_app(app_id):
    """Описание игры из API Steam (поле data ответа)."""
    url = f'{API_URL}?{urlencode({"appids": app_id, "cc": "ua", "l": "russian"})}'
    try:
        payload = json.loads(_download(url, MAX_JSON_BYTES))
    except (OSError, ValueError) as error:  # нет сети, ошибка HTTP, не JSON
        raise SteamImportError(f'Steam не ответил: {error}') from error

    entry = (payload or {}).get(str(app_id)) or {}
    if not entry.get('success'):
        raise SteamImportError(f'В Steam нет игры с номером {app_id}.')
    data = entry['data']
    if data.get('type') != 'game':
        raise SteamImportError(f'«{data.get("name")}» в Steam — не игра (тип «{data.get("type")}»).')
    return data


def html_to_text(value):
    """Описание из Steam (HTML) — в обычный текст с абзацами: сайт выводит его через linebreaks."""
    value = re.sub(r'<\s*br\s*/?\s*>', '\n', value or '', flags=re.IGNORECASE)
    value = re.sub(r'<\s*li[^>]*>', '\n• ', value, flags=re.IGNORECASE)
    # Абзацы и заголовки — с пустой строкой и до, и после: у Steam заголовок часто идёт сразу за текстом
    value = re.sub(r'<\s*/?\s*(p|h[1-6]|ul|ol|div)\b[^>]*>', '\n\n', value, flags=re.IGNORECASE)
    value = html.unescape(strip_tags(value))
    text = '\n'.join(line.strip() for line in value.splitlines())
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def _cut(text, limit):
    """Обрезает текст до лимита поля — по последнему абзацу или слову, чтобы не рвать слова."""
    if len(text) <= limit:
        return text
    head = text[:limit - 1]
    for separator in ('\n\n', '\n', ' '):
        if separator in head[limit // 2:]:
            head = head.rsplit(separator, 1)[0]
            break
    return head.rstrip() + '…'


def parse_release_date(value):
    """«16 мая. 2011 г.» → date. Без точного дня («Скоро», «2026») — None."""
    match = re.search(r'(\d{1,2})\s+([а-яё]+)\.?,?\s+(\d{4})', (value or '').lower())
    if not match:
        return None
    day, word, year = match.groups()
    month = next((number for prefix, number in MONTHS if word.startswith(prefix)), None)
    if month is None:
        return None
    try:
        return date(int(year), month, int(day))
    except ValueError:
        return None


def age_rating(data):
    """Возрастной рейтинг сайта: из «required_age» Steam, а если его нет — из PEGI."""
    pegi = ((data.get('ratings') or {}).get('pegi') or {}).get('rating')
    for value in (data.get('required_age'), pegi):
        try:
            age = int(str(value).strip().rstrip('+'))
        except (TypeError, ValueError):
            continue
        if age > 0:
            return next((f'{step}+' for step in AGE_STEPS if age >= step), '0+')
    return ''


def size_gb(data):
    """Размер игры из минимальных требований («Место на диске: 15 GB»)."""
    requirements = data.get('pc_requirements')
    text = html.unescape(strip_tags(requirements.get('minimum', ''))) if isinstance(requirements, dict) else ''
    match = SIZE_RE.search(text)
    if not match:
        return None
    number = Decimal(match.group(1).replace(',', '.'))
    if match.group(2).lower() in ('мб', 'mb'):
        number /= 1024
    return max(number, Decimal('0.1')).quantize(Decimal('0.1'))


def game_fields(data):
    """Поля игры по данным Steam и заметки: что администратору стоит проверить."""
    notes = []
    title = data.get('name', '').strip()
    if len(title) > 60:
        notes.append(f'Название длиннее 60 символов и обрезано: «{title}».')

    price, discount = Decimal(0), 0
    overview = data.get('price_overview') or {}
    if overview.get('currency') == 'UAH':
        price = (Decimal(overview.get('initial', 0)) / 100).quantize(Decimal('0.01'))
        discount = int(overview.get('discount_percent') or 0)
        if discount:
            notes.append(f'В Steam сейчас скидка {discount}% — она перенесена без срока: '
                         f'укажите «Скидка до» или уберите скидку.')
    elif not data.get('is_free'):
        notes.append('Steam не показал цену в гривнах — укажите цену сами.')

    release = data.get('release_date') or {}
    release_date = parse_release_date(release.get('date'))
    if release_date is None:
        notes.append(f'Дата выхода в Steam — «{release.get("date") or "не указана"}», поставлена сегодняшняя: проверьте её.')

    return {
        'title': title[:60],
        'description': _cut(html_to_text(data.get('short_description')), 300),
        'long_description': _cut(html_to_text(data.get('about_the_game') or data.get('detailed_description')), 5000),
        'price': price,
        'discount': discount,
        'age_rating': age_rating(data),
        'release_date': release_date or date.today(),
        'size_gb': size_gb(data),
    }, notes


def match_genres(data):
    """Жанры сайта, которые есть у игры в Steam (с учётом других названий), и жанры Steam, которых на сайте нет."""
    site = {genre.name.lower(): genre for genre in Genre.objects.all()}
    steam_genres = [item.get('description', '') for item in data.get('genres') or []]
    categories = [item.get('description', '') for item in data.get('categories') or []]
    content = [CONTENT_GENRES.get(number) for number in (data.get('content_descriptors') or {}).get('ids') or []]

    found, missing = {}, []
    for name in steam_genres + categories + content:
        if not name:
            continue
        key = GENRE_ALIASES.get(name.lower(), name.lower())
        if key in site:
            found[site[key].pk] = site[key]
        elif name in steam_genres:
            missing.append(name)  # об особенностях вроде «Достижения Steam» не сообщаем — их слишком много
    return list(found.values()), missing


def _image(urls, name, notes, what):
    """Картинка для ImageField с первого адреса, откуда её удалось скачать, или None (тогда — заметка).

    name — имя файла без расширения: расширение ставится по самой картинке. Из .ico берётся самый
    крупный размер (Pillow открывает его первым) и сохраняется в PNG — так иконку покажет любой браузер.
    """
    for url in filter(None, urls):
        try:
            data = _download(url, MAX_IMAGE_BYTES)
            with Image.open(BytesIO(data)) as image:
                if image.format == 'ICO':
                    png = BytesIO()
                    image.convert('RGBA').save(png, 'PNG')
                    return ContentFile(png.getvalue(), name=f'{name}.png')
                image.verify()
                extension = IMAGE_EXTENSIONS.get(image.format)
        except Exception:  # noqa: BLE001 — картинки необязательны: пробуем следующий адрес
            continue
        if extension:
            return ContentFile(data, name=f'{name}.{extension}')
    notes.append(f'Не удалось скачать {what} — добавьте вручную.')
    return None


def import_game(app_id, author):
    """Создаёт по данным Steam игру-черновик со скриншотами. Возвращает (игра, заметки)."""
    data = fetch_app(app_id)
    fields, notes = game_fields(data)
    existing = Game.all_objects.filter(title__iexact=fields['title']).first()
    if existing:
        raise SteamImportError(f'«{existing.title}» уже есть в магазине.')

    genres, missing = match_genres(data)
    if missing:
        notes.append(f'Этих жанров Steam нет на сайте: {", ".join(missing)} — добавьте их, если нужно.')

    # Сначала всё скачиваем, а потом быстро сохраняем одной транзакцией.
    # Шапка библиотеки: library_hero (1920×620 — сайт крупнее и не показывает), без неё — library_hero_2x
    assets = fetch_assets(app_id)
    hero_urls = [asset_url(assets, 'library_hero'), asset_url(assets, 'library_hero_2x'), HERO_URL.format(app_id=app_id)]
    cover = _image([data.get('header_image')], f'steam_{app_id}_header', notes, 'обложку')
    cover_hd = _image(hero_urls, f'steam_{app_id}_hero', notes, 'HD обложку')
    icon = _image(icon_urls(app_id, assets), f'steam_{app_id}_icon', notes, 'иконку')
    shots = [
        _image([shot.get('path_full')], f'steam_{app_id}_{number}', notes, f'скриншот {number}')
        for number, shot in enumerate((data.get('screenshots') or [])[:MAX_SCREENSHOTS], start=1)
    ]

    with transaction.atomic():
        game = Game(author=author, is_published=False, **fields)
        if cover:
            game.cover.save(cover.name, cover, save=False)
        if cover_hd:
            game.cover_hd.save(cover_hd.name, cover_hd, save=False)
        if icon:
            game.icon.save(icon.name, icon, save=False)
        game.save()
        game.genres.set(genres)
        for shot in filter(None, shots):
            screenshot = Screenshot(game=game)
            screenshot.image.save(shot.name, shot)
    return game, notes
