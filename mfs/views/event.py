"""Новогодний ивент «Охота за подарками»: страница ивента, сбор подарков и настройки наград."""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .. import gift_hunt as hunt_rules
from ..models import Profile
from .common import _is_ajax


def gift_hunt(request):
    start, end = hunt_rules.period()
    now = timezone.now()
    hunt = hunt_rules.get_hunt(request.user, create=True) if request.user.is_authenticated else None
    found = hunt.found_count if hunt else 0
    opened = set(hunt.opened) if hunt else set()
    # Награда спрятана под подарочной обёрткой: закрыта, пока не найдено нужное число подарков;
    # потом её можно «распаковать», и она показывается крупно
    rewards = [
        {
            'need': need, 'code': code, 'title': title, 'text': text,
            'progress': min(found, need),
            'left': max(need - found, 0),
            'state': 'opened' if code in opened else 'ready' if found >= need else 'locked',
            'look': hunt_rules.LOOKS[i],  # у каждого приза своя подарочная бумага
        }
        for i, (need, code, title, text) in enumerate(hunt_rules.REWARDS)
    ]
    return render(request, 'store/event.html', {
        'start': start,
        'end': end,
        'last_day': end - timedelta(seconds=1),
        'not_started': now < start,
        'finished': now >= end,
        'hunt': hunt,
        'found': found,
        'total': hunt_rules.TOTAL,
        'percent': round(found * 100 / hunt_rules.TOTAL),
        'rewards': rewards,
        'hint': hunt_rules.hint(hunt, now),
        'badge_title': hunt_rules.BADGE_TITLE,
        'coupon_percent': hunt_rules.COUPON_PERCENT,
    })


@require_POST
def gift_hunt_collect(request):
    """Нажатие на коробочку: засчитывает подарок по её коду."""
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'login_required'}, status=401)
    try:
        found, reward = hunt_rules.collect(request.user, request.POST.get('token', ''))
    except hunt_rules.CollectError as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
    return JsonResponse({
        'status': 'success',
        'found': found,
        'total': hunt_rules.TOTAL,
        'reward': reward[2] if reward else '',
    })


@login_required
@require_POST
def gift_hunt_open(request, code):
    """Распаковать полученную награду на странице ивента. Закрытую (подарков ещё мало) открыть нельзя."""
    hunt = hunt_rules.get_hunt(request.user)
    if code not in {r[1] for r in hunt_rules.REWARDS} or not hunt_rules.has_reward(hunt, code):
        return JsonResponse({'status': 'error', 'message': 'Эту награду пока нельзя открыть.'}, status=400)
    if code not in hunt.opened:
        hunt.opened = hunt.opened + [code]
        hunt.save(update_fields=['opened'])
    if _is_ajax(request):
        return JsonResponse({'status': 'success'})
    return redirect(f"{reverse('mfs:gift_hunt')}#reward-{code}")


@login_required
@require_POST
def gift_hunt_settings(request):
    """Включить или снять полученные награды: фон, снегопад, рамку."""
    hunt = hunt_rules.get_hunt(request.user)
    if hunt is None:
        return redirect('mfs:gift_hunt')
    if hunt_rules.has_reward(hunt, 'bg'):
        hunt.show_profile_bg = 'bg' in request.POST
    if hunt_rules.has_reward(hunt, 'snow'):
        hunt.show_profile_snow = 'snow' in request.POST
    hunt.save(update_fields=['show_profile_bg', 'show_profile_snow'])
    if hunt_rules.has_reward(hunt, 'frame'):
        Profile.objects.filter(user=request.user).update(winter_frame='frame' in request.POST)
    messages.success(request, 'Награды сохранены.')
    return redirect('mfs:gift_hunt')
