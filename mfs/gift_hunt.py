"""Новогодний ивент «Охота за подарками».

У каждого игрока по сайту спрятано 25 подарков: места выбираются случайно при первом заходе во время ивента.
На странице с подарком появляется коробочка с подписанным кодом; нажатие отправляет код на сервер, и подарок
засчитывается. Без кода (то есть без захода на нужную страницу) подарок не собрать.
"""
import random
from datetime import datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone

from .models import Game, Gift, GiftHunt, News, Profile

TOTAL = 25
HINT_AFTER = timedelta(days=2)  # столько без находок — и на странице ивента появляется подсказка
COUPON_PERCENT = 20
TOKEN_SALT = 'gift-hunt'
TOKEN_MAX_AGE = 60 * 60 * 24  # код коробочки действует сутки: достаточно, даже если вкладка висела открытой

# Награды: сколько подарков нужно, код и описание
REWARDS = [
    (5, 'bg', 'Зимний фон профиля', 'Карточка профиля покрывается инеем — видят все, кто зайдёт к вам.'),
    (10, 'coupon', f'Скидка {COUPON_PERCENT}% на одну игру',
     'Купон применяется в корзине к самой дорогой игре. Действует один раз.'),
    (20, 'snow', 'Снегопад в профиле', 'Над баннером вашего профиля идёт снег.'),
    (25, 'frame', 'Новогодняя рамка и значок',
     'Ледяная рамка вокруг аватарки в профиле, отзывах и у друзей, а в профиле — значок «Охотник за подарками 2026».'),
]
BADGE_TITLE = 'Охотник за подарками 2026'

# Расцветки подарочной бумаги: по одной на каждый приз (по порядку REWARDS), и по кругу — у коробочек
# на страницах сайта, чтобы подарки не были одинаковыми. Сами цвета — в style.css ([data-look="…"])
LOOKS = tuple(Gift.Wrap.values)  # ice, candy, pine, star — та же бумага, в которую заворачивают подарки друзьям

# Страницы, где может лежать подарок, и как они называются в подсказке
PAGES = {
    'index': 'на главной',
    'catalog': 'в каталоге',
    'news': 'в списке новостей',
    'library': 'в библиотеке',
    'cart_detail': 'в корзине',
    'profile': 'в вашем профиле',
    'settings': 'в настройках',
}


def period():
    """Начало и конец ивента (конец не включительно). В настройках можно задать свои — например, для проверки."""
    start = getattr(settings, 'GIFT_HUNT_START', None) or datetime(2026, 12, 15)
    end = getattr(settings, 'GIFT_HUNT_END', None) or datetime(2027, 1, 15)
    # Даты из .env приходят без часового пояса — считаем их киевскими, как и даты по умолчанию
    return tuple(timezone.make_aware(d) if timezone.is_naive(d) else d for d in (start, end))


def is_active(now=None):
    start, end = period()
    return start <= (now or timezone.now()) < end


def _pick_spots(rng):
    """25 мест: все общие страницы, остальное — случайные страницы игр и новостей.
    Если страниц меньше 25, на одной странице может лежать несколько подарков — они появляются по очереди."""
    pool = [f'game:{pk}' for pk in Game.objects.values_list('pk', flat=True)]
    pool += [f'news:{pk}' for pk in News.objects.filter(is_published=True).values_list('pk', flat=True)]
    spots = list(PAGES)
    rng.shuffle(pool)
    spots += pool[:TOTAL - len(spots)]
    while len(spots) < TOTAL:
        spots.append(rng.choice(spots))
    rng.shuffle(spots)
    return spots


def get_hunt(user, create=False):
    """Охота игрока. Создаётся только во время ивента и только когда это нужно (create=True)."""
    hunt = GiftHunt.objects.filter(user=user).first()
    if hunt is None and create and is_active():
        hunt, _ = GiftHunt.objects.get_or_create(user=user, defaults={'spots': _pick_spots(random.Random())})
    return hunt


def current_spot(request):
    """Место текущей страницы: 'index', 'game:13'… или None, если на этой странице подарков не бывает."""
    match = getattr(request, 'resolver_match', None)
    if not match or match.namespace != 'mfs':
        return None
    if match.url_name == 'game_detail':
        return f"game:{match.kwargs.get('game_id')}"
    if match.url_name == 'news_detail':
        return f"news:{match.kwargs.get('pk')}"
    return match.url_name if match.url_name in PAGES else None


def box_for(request):
    """Коробочка для текущей страницы: код и место на экране. None — подарка здесь нет."""
    if not is_active() or request.method != 'GET':
        return None
    spot = current_spot(request)
    if spot is None:
        return None
    if not request.user.is_authenticated:
        # Гостям показываем один подарок на главной: по нажатию предложим войти
        return {'guest': True, 'x': '0.82', 'y': '0.35', 'look': LOOKS[1]} if spot == 'index' else None

    hunt = get_hunt(request.user, create=True)
    found = set(hunt.found)
    index = next((i for i, s in enumerate(hunt.spots) if s == spot and i not in found), None)
    if index is None:
        return None
    rng = random.Random(f'{request.user.pk}:{index}')  # место на странице не прыгает при обновлении
    # Доли — строками: числа шаблон вывел бы по-русски, с запятой («0,45»), и JS их не разобрал бы
    return {
        'token': signing.dumps({'u': request.user.pk, 'i': index}, salt=TOKEN_SALT),
        'x': f'{rng.uniform(0.04, 0.92):.3f}',
        'y': f'{rng.uniform(0.2, 0.85):.3f}',
        'look': LOOKS[index % len(LOOKS)],
    }


class CollectError(Exception):
    pass


def collect(user, token):
    """Засчитывает подарок по коду коробочки. Возвращает (сколько найдено, открытая награда или None)."""
    if not is_active():
        raise CollectError('Ивент уже закончился.')
    try:
        data = signing.loads(token, salt=TOKEN_SALT, max_age=TOKEN_MAX_AGE)
    except signing.BadSignature:
        raise CollectError('Подарок не найден. Обновите страницу.')
    if data.get('u') != user.pk:
        raise CollectError('Это не ваш подарок.')

    with transaction.atomic():
        hunt = GiftHunt.objects.select_for_update().filter(user=user).first()
        index = data.get('i')
        if hunt is None or not isinstance(index, int) or not 0 <= index < len(hunt.spots):
            raise CollectError('Подарок не найден. Обновите страницу.')
        if index in hunt.found:
            return hunt.found_count, None  # повторное нажатие ничего не ломает
        hunt.found = hunt.found + [index]
        hunt.found_count = len(hunt.found)
        hunt.last_found_at = timezone.now()
        hunt.save(update_fields=['found', 'found_count', 'last_found_at'])
        if hunt.found_count >= TOTAL:
            Profile.objects.filter(user=user).update(winter_frame=True)

    reward = next((r for r in REWARDS if r[0] == hunt.found_count), None)
    return hunt.found_count, reward


def hint(hunt, now=None):
    """Подсказка, где искать, если игрок давно ничего не находил. None — подсказка не нужна."""
    now = now or timezone.now()
    if hunt is None or hunt.found_count >= len(hunt.spots) or not is_active(now):
        return None
    if (hunt.last_found_at or hunt.started_at) > now - HINT_AFTER:
        return None
    found = set(hunt.found)
    spot = next(s for i, s in enumerate(hunt.spots) if i not in found)
    if spot.startswith('game:'):
        return 'на странице одной из игр'
    if spot.startswith('news:'):
        return 'в одной из новостей'
    return PAGES.get(spot)


def has_reward(hunt, code):
    need = next(r[0] for r in REWARDS if r[1] == code)
    return hunt is not None and hunt.found_count >= need


def coupon_available(user):
    if not user.is_authenticated:
        return False
    hunt = get_hunt(user)
    return has_reward(hunt, 'coupon') and hunt.coupon_used_at is None


def coupon_target(games):
    """К какой игре применится купон (самая дорогая с учётом скидки) и сколько он сэкономит."""
    priced = [g for g in games if g.discounted_price > 0]
    if not priced:
        return None, Decimal(0)
    game = max(priced, key=lambda g: g.discounted_price)
    saving = (game.discounted_price * Decimal(COUPON_PERCENT) / 100).quantize(Decimal('0.01'))
    return game, saving
