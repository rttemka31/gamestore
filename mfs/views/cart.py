"""Корзина и оформление покупки."""
from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.http import require_POST

from .. import gift_hunt as hunt_rules
from ..models import Game, Gift, GiftHunt, UserLibrary, Wishlist
from .common import _cart_ids, _friend_profiles, _get_cart, _is_ajax, _my_profile, _safe_url, _user_game_state

GIFT_MESSAGE_LENGTH = 200
GIFT_MAX_DELAY = timedelta(days=365)  # запланировать подарок можно не дальше чем на год вперёд


def _parse_deliver_at(raw):
    """Время вручения из поля datetime-local («2026-11-30T12:00», по Киеву). Возвращает (время, ошибка)."""
    if not raw:
        return None, None
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        return None, 'Не удалось разобрать дату вручения.'
    if timezone.is_naive(moment):
        moment = timezone.make_aware(moment)
    now = timezone.now()
    if moment <= now + timedelta(minutes=1):
        return None, 'Время вручения должно быть в будущем.'
    if moment > now + GIFT_MAX_DELAY:
        return None, 'Запланировать подарок можно не больше чем на год вперёд.'
    return moment, None


@require_POST
def remove_from_cart(request, game_id):
    cart = _get_cart(request)
    cart.pop(str(game_id), None)
    request.session['cart'] = cart
    return redirect('mfs:cart_detail')


@require_POST
def add_to_cart(request, game_id):
    back_url = _safe_url(request, request.META.get('HTTP_REFERER'), reverse('mfs:index'))

    if not request.user.is_authenticated:
        if _is_ajax(request):
            return JsonResponse({'status': 'login_required'}, status=401)
        return redirect_to_login(back_url)

    game = get_object_or_404(Game.objects, pk=game_id)
    cart = _get_cart(request)
    owned = request.user.purchased_games.filter(pk=game.pk).exists()

    if not owned:
        cart[str(game.pk)] = 1
        request.session['cart'] = cart

    if _is_ajax(request):
        return JsonResponse({'status': 'owned' if owned else 'ok', 'cart_count': len(cart)})

    return redirect(back_url)


def cart_detail(request):
    game_ids = _cart_ids(request)
    state = _user_game_state(request)

    cart_items = list(Game.objects.filter(id__in=game_ids).prefetch_related('genres'))
    recommended_games = (
        Game.objects.exclude(id__in=game_ids + state['owned_game_ids'])
        .prefetch_related('genres')[:3]
    )

    total_price = sum(game.discounted_price for game in cart_items)
    full_price = sum(game.price for game in cart_items)
    total_discount = full_price - total_price

    # Купон новогоднего ивента: −20% на самую дорогую игру, если игрок его включил
    coupon_available = hunt_rules.coupon_available(request.user)
    coupon_game, coupon_saving = _coupon_in_cart(request, cart_items) if coupon_available else (None, 0)

    return render(request, 'store/cart.html', {
        'cart_items': cart_items,
        'total_price': total_price - coupon_saving,
        # «Стоимость» — без скидок: иначе строка «Скидка» под ней выглядела бы ещё одним вычетом
        'full_price': full_price,
        'total_discount': total_discount,
        'recommended_games': recommended_games,
        'coupon_available': coupon_available,
        'coupon_applied': coupon_game is not None,
        'coupon_game': coupon_game,
        'coupon_saving': coupon_saving,
        'coupon_percent': hunt_rules.COUPON_PERCENT,
    })


def _coupon_in_cart(request, games):
    """(игра, экономия) по купону ивента, если он включён в корзине; иначе (None, 0)."""
    if not request.session.get('gift_coupon'):
        return None, 0
    return hunt_rules.coupon_target(games)


@login_required
@require_POST
def gift_coupon_toggle(request):
    """Включить или убрать купон ивента в корзине. Списывается он только при покупке.

    Состояние берётся из того, что видно в корзине, а не из флага в сессии: флаг мог остаться
    включённым после удаления платной игры, и тогда «Применить» молча выключал бы купон.
    """
    games = list(Game.objects.filter(id__in=_cart_ids(request)))
    applied, _ = _coupon_in_cart(request, games)
    if applied is not None or not hunt_rules.coupon_available(request.user):
        request.session['gift_coupon'] = False
    elif hunt_rules.coupon_target(games)[0] is None:
        request.session['gift_coupon'] = False
        messages.error(request, 'Купон действует только на платные игры — добавьте в корзину игру, которая стоит денег.')
    else:
        request.session['gift_coupon'] = True
    return redirect('mfs:cart_detail')


@login_required
def checkout(request):
    # Только POST: покупка не должна срабатывать от перехода по ссылке
    if request.method != 'POST':
        return redirect('mfs:cart_detail')

    games = list(Game.objects.filter(id__in=_cart_ids(request)))
    coupon_game, coupon_saving = (
        _coupon_in_cart(request, games) if hunt_rules.coupon_available(request.user) else (None, 0)
    )

    with transaction.atomic():
        request.user.purchased_games.add(*games)
        UserLibrary.objects.bulk_create(
            # Цена со скидкой (и купоном ивента) на момент покупки — для статистики продаж в админке
            [
                UserLibrary(
                    user=request.user, game=game,
                    price_paid=game.discounted_price - (coupon_saving if game == coupon_game else 0),
                )
                for game in games
            ],
            ignore_conflicts=True,
        )
        if coupon_game is not None:
            GiftHunt.objects.filter(user=request.user).update(coupon_used_at=timezone.now())
        Wishlist.games.through.objects.filter(wishlist__user=request.user, game__in=games).delete()

    request.session['cart'] = {}
    request.session.pop('gift_coupon', None)

    if games:
        messages.success(request, 'Покупка завершена! Игры добавлены в библиотеку.')
    return redirect('mfs:library')


@login_required
@require_POST
def gift_game(request, game_id):
    """Дарит платную игру другу: она сразу попадает в его библиотеку, как при обычной покупке."""
    game = get_object_or_404(Game.objects, pk=game_id)
    back = reverse('mfs:game_detail', args=[game.pk])

    if game.discounted_price <= 0:
        messages.error(request, 'Подарить можно только платную игру.')
        return redirect(back)

    # Дарить можно только друзьям: id получателя сверяется со списком друзей, а не берётся на веру
    friend_id = request.POST.get('friend', '')
    friend = next(
        (p.user for p in _friend_profiles(_my_profile(request)) if str(p.user_id) == friend_id), None,
    )
    if friend is None:
        messages.error(request, 'Выберите друга, которому хотите подарить игру.')
        return redirect(back)

    message = request.POST.get('message', '').strip()[:GIFT_MESSAGE_LENGTH]
    wrap = request.POST.get('wrap', '')
    if wrap not in Gift.Wrap.values:
        wrap = Gift.Wrap.CANDY
    deliver_at, error = _parse_deliver_at(request.POST.get('deliver_at', '').strip())
    if error:
        messages.error(request, error)
        return redirect(back)

    with transaction.atomic():
        if game.owners.filter(pk=friend.pk).exists():
            messages.error(request, f'У {friend.username} уже есть эта игра.')
            return redirect(back)
        if Gift.objects.filter(receiver=friend, game=game, delivered=False).exists():
            messages.error(request, f'Эта игра уже запланирована в подарок {friend.username}.')
            return redirect(back)
        gift = Gift(sender=request.user, receiver=friend, game=game, message=message,
                    price=game.discounted_price, wrap=wrap)
        if deliver_at:
            # Игра придёт в назначенное время (ScheduledTasksMiddleware), до тех пор её можно отменить
            gift.deliver_at, gift.delivered = deliver_at, False
        else:
            gift.deliver()
        gift.save()

    if deliver_at:
        when = date_format(timezone.localtime(deliver_at), 'j E в H:i')
        messages.success(request, f'Подарок запланирован: {friend.username} получит «{game.title}» {when}.')
    else:
        messages.success(request, f'Игра «{game.title}» подарена {friend.username}!')
    return redirect(back)


@login_required
@require_POST
def gift_cancel(request, pk):
    """Отменить свой отложенный подарок, пока он не вручён."""
    gift = get_object_or_404(Gift, pk=pk, sender=request.user, delivered=False)
    back = reverse('mfs:game_detail', args=[gift.game_id])
    gift.delete()
    messages.success(request, 'Подарок отменён.')
    return redirect(back)


@login_required
@require_POST
def gifts_seen(request):
    """Получатель закрыл окно «Вам подарили игру»: больше его не показываем."""
    ids = [int(pk) for pk in request.POST.getlist('ids') if pk.isdigit()]
    Gift.objects.filter(receiver=request.user, pk__in=ids).update(seen=True)
    return JsonResponse({'status': 'success'})


@login_required
def purchase_history(request):
    """История покупок: свои покупки, подарки друзьям и подарки себе, сколько всего потрачено.
    Отдельной таблицы нет: покупки — это записи библиотеки, подарки — Gift. Полученный подарок тоже
    лежит в библиотеке (с ценой — для статистики продаж), поэтому из покупок он исключается."""
    user = request.user
    received = list(Gift.objects.filter(receiver=user, delivered=True)
                    .select_related('sender', 'game').order_by('-created_at', '-pk'))
    sent = list(Gift.objects.filter(sender=user)
                .select_related('receiver', 'game').order_by('delivered', '-created_at', '-pk'))
    purchases = list(UserLibrary.objects.filter(user=user)
                     .exclude(game_id__in=[gift.game_id for gift in received])
                     .select_related('game').order_by('-purchased_at', '-pk'))

    spent_purchases = sum(entry.price_paid or 0 for entry in purchases)
    spent_gifts = sum(gift.price or 0 for gift in sent)
    return render(request, 'store/purchases.html', {
        'purchases': purchases,
        'sent_gifts': sent,
        'received_gifts': received,
        'spent_purchases': spent_purchases,
        'spent_gifts': spent_gifts,
        'spent_total': spent_purchases + spent_gifts,
        # Старые покупки и подарки сделаны до того, как магазин начал записывать цену: в итог они не входят
        'unknown_prices': sum(entry.price_paid is None for entry in purchases) + sum(gift.price is None for gift in sent),
    })
