import logging
import re

from PIL import Image
from django import template
from django.core.cache import cache
from django.utils.html import escape
from django.utils.safestring import mark_safe

from .. import gift_hunt as hunt_rules
from ..models import Gift, UserLibrary

register = template.Library()
logger = logging.getLogger(__name__)

BOLD_RE = re.compile(r'\*\*(.+?)\*\*')
URL_RE = re.compile(r'https?://[^\s<]+')


def _format_inline(text):
    html = BOLD_RE.sub(r'<strong>\1</strong>', escape(text))
    return URL_RE.sub(lambda m: f'<a href="{m.group(0)}" target="_blank" rel="noopener noreferrer">{m.group(0)}</a>', html)


@register.filter
def thumb(field, spec):
    """Превью картинки: {{ shot.image|thumb:"200x110" }} — обрезка, {{ game.cover_hd|thumb:"1280" }} — по ширине."""
    from ..thumbnails import thumbnail_url
    return thumbnail_url(field, spec)


@register.filter
def banner_tint(field):
    """Средний цвет баннера («rgb(r, g, b)») — им слегка окрашена карточка профиля.

    Насыщенные пиксели весят больше серых, чтобы цвет брался из картинки, а не из тёмного фона;
    так же считает store.js, когда баннер меняют в режиме правки. Цвет нужен сразу в HTML:
    если считать его только в браузере, карточка на миг остаётся серой. Ответ кэшируется
    по имени файла — у каждой загрузки имя своё.
    """
    if not field:
        return ''
    key = f'banner-tint:{field.name}'
    color = cache.get(key)
    if color is None:
        color = ''
        try:
            with Image.open(field.path) as img:
                img.draft('RGB', (96, 96))  # JPEG сразу читается уменьшенным — быстро даже для больших файлов
                data = img.convert('RGB').resize((24, 24)).tobytes()
            r = g = b = total = 0.0
            for i in range(0, len(data), 3):
                pr, pg, pb = data[i], data[i + 1], data[i + 2]
                weight = (max(pr, pg, pb) - min(pr, pg, pb)) / 255 + 0.05
                r += pr * weight
                g += pg * weight
                b += pb * weight
                total += weight
            color = f'rgb({round(r / total)}, {round(g / total)}, {round(b / total)})'
        except Exception:
            logger.warning('Не удалось посчитать цвет баннера %s', field.name, exc_info=True)
        cache.set(key, color, None)
    return color


@register.filter
def absolute_url(url, request):
    """Полный адрес с доменом — для превью ссылок (og:image): Discord и Telegram не понимают относительные."""
    return request.build_absolute_uri(url) if request and url else url


@register.filter
def playtime(seconds):
    """Время в игре: до часа — минуты («45 мин»), дальше часы с десятыми («12,6 ч», «3 ч»)."""
    seconds = int(seconds or 0)
    if seconds < 3600:
        return f'{seconds // 60} мин'
    return f'{hours_display(seconds)} ч'


@register.filter
def playtime_words(seconds):
    """Время в игре словами: «17 минут», «1 час», «12,5 часа», «5 часов»."""
    seconds = int(seconds or 0)
    if seconds < 3600:
        minutes = seconds // 60
        return f'{minutes} {ru_plural(minutes, "минута,минуты,минут")}'
    hours = hours_display(seconds)
    if ',' in hours:  # дробное число часов: «12,5 часа»
        return f'{hours} часа'
    return f'{hours} {ru_plural(int(hours), "час,часа,часов")}'


def hours_display(seconds):
    """Часы с одной цифрой после запятой, без лишнего нуля: 12,6 / 3 / 128."""
    text = f'{round(seconds / 3600, 1):.1f}'.removesuffix('.0')
    return text.replace('.', ',')


@register.filter
def news_format(text):
    """Текст новости в HTML: абзацы, **жирный**, списки «- пункт» и ссылки. Всё остальное экранируется."""
    blocks, paragraph, items = [], [], []

    def flush():
        if paragraph:
            blocks.append(f'<p>{"<br>".join(paragraph)}</p>')
            paragraph.clear()
        if items:
            blocks.append(f'<ul>{"".join(f"<li>{item}</li>" for item in items)}</ul>')
            items.clear()

    for line in str(text).splitlines():
        line = line.strip()
        if line.startswith(('- ', '* ', '• ')):
            if paragraph:
                flush()
            items.append(_format_inline(line[2:]))
        elif line:
            if items:
                flush()
            paragraph.append(_format_inline(line))
        else:
            flush()
    flush()

    return mark_safe(''.join(blocks))


@register.filter
def news_plain(text):
    """Текст новости без разметки — для короткого анонса в списке."""
    return ' '.join(re.sub(r'\*\*|^\s*[-*] ', '', str(text), flags=re.M).split())


def is_developer(user):
    """Автор хотя бы одной игры. Результат запоминается на объекте: в списках друзей
    и отзывах роль одного человека может понадобиться несколько раз."""
    if not hasattr(user, '_is_developer'):
        user._is_developer = user.game_set.exists()
    return user._is_developer


@register.filter
def user_status(user):
    """Роль пользователя со своим значком: «Создатель», «Админ», «Разработчик» или «Пользователь».

    «Разработчик» выдаётся сам — любому, кто указан автором хотя бы одной игры.
    Значки — символы из спрайта _role_icons.html, который подключён в base.html.
    """
    if user.is_superuser:
        key, label = 'creator', 'Создатель'
    elif user.is_staff:
        key, label = 'admin', 'Админ'
    elif is_developer(user):
        key, label = 'developer', 'Разработчик'
    else:
        key, label = 'user', 'Пользователь'
    return mark_safe(
        f'<svg class="role-icon role-icon-{key}" aria-hidden="true"><use href="#role-{key}"></use></svg>{label}'
    )


@register.filter
def ru_plural(value, forms):
    """{{ count|ru_plural:"отзыв,отзыва,отзывов" }} — русское склонение по числу."""
    one, few, many = forms.split(',')
    number = abs(int(value))
    if 11 <= number % 100 <= 14:
        return many
    if number % 10 == 1:
        return one
    if 2 <= number % 10 <= 4:
        return few
    return many


SITE_VERSION_CACHE_KEY = 'site-version'


@register.simple_tag
def site_version():
    """Версия сайта для подвала: та же, что в разделе «О сайте» настроек.
    Подвал есть на каждой странице, поэтому версия кэшируется; при изменении новостей кэш сбрасывается."""
    from ..views.accounts import _site_version  # здесь, а не наверху: представления сами импортируют эти фильтры
    return cache.get_or_set(SITE_VERSION_CACHE_KEY, lambda: _site_version() or {}, 300)


@register.simple_tag(takes_context=True)
def new_gifts(context):
    """Подарки, о которых получатель ещё не знает: окно «Вам подарили игру» показывается на любой странице."""
    user = getattr(context.get('request'), 'user', None)
    if not user or not user.is_authenticated:
        return []
    return list(Gift.objects.filter(receiver=user, seen=False, delivered=True)
                .select_related('sender', 'game').order_by('created_at'))


@register.simple_tag(takes_context=True)
def library_new_count(context):
    """Сколько игр куплено или подарено, но ещё не открыто в библиотеке: счётчик у «Библиотеки» в шапке."""
    user = getattr(context.get('request'), 'user', None)
    if not user or not user.is_authenticated:
        return 0
    return UserLibrary.objects.filter(user=user, is_new=True).count()


@register.simple_tag(takes_context=True)
def gift_hunt_nav(context):
    """Счётчик «Охоты за подарками» в шапке: только пока идёт ивент. None — счётчик не нужен."""
    request = context.get('request')
    if request is None or not hunt_rules.is_active():
        return None
    hunt = hunt_rules.get_hunt(request.user) if request.user.is_authenticated else None
    return {'found': hunt.found_count if hunt else 0, 'total': hunt_rules.TOTAL}


@register.simple_tag(takes_context=True)
def gift_hunt_box(context):
    """Коробочка с подарком, если на этой странице у игрока спрятан ещё не найденный подарок."""
    request = context.get('request')
    return hunt_rules.box_for(request) if request is not None else None


@register.simple_tag
def gift_hunt_rewards(user):
    """Награды ивента, которые видны в профиле: зимний фон, снегопад и значок.
    own_bg / own_frame — фон и рамка получены (их можно выбрать в оформлении профиля), даже если сейчас сняты."""
    hunt = hunt_rules.get_hunt(user)
    if hunt is None:
        return {}
    own_bg = hunt_rules.has_reward(hunt, 'bg')
    own_frame = hunt_rules.has_reward(hunt, 'frame')
    return {
        'bg': hunt.show_profile_bg and own_bg,
        'snow': hunt.show_profile_snow and hunt_rules.has_reward(hunt, 'snow'),
        'badge': hunt_rules.BADGE_TITLE if own_frame else '',
        'own_bg': own_bg,
        'own_frame': own_frame,
    }
