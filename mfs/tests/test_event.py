"""Новогодний ивент «Охота за подарками»: подарки на страницах, сбор, награды, купон и подсказки."""
import re
from datetime import timedelta
from decimal import Decimal

from django.core import signing
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from .. import gift_hunt as hunt_rules
from ..models import Game, GiftHunt, Profile, UserLibrary
from .base import StoreTestCase

NOW = timezone.now()
EVENT_ON = {'GIFT_HUNT_START': NOW - timedelta(days=1), 'GIFT_HUNT_END': NOW + timedelta(days=30)}
TOKEN_RE = re.compile(r'data-token="([^"]+)"')


@override_settings(**EVENT_ON)
class GiftHuntTests(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def collect(self, token):
        return self.client.post(reverse('mfs:gift_hunt_collect'), {'token': token})

    def token_on(self, url):
        match = TOKEN_RE.search(self.client.get(url).content.decode())
        return match and match.group(1)

    def test_each_player_gets_25_spots_including_every_page(self):
        self.client.get(reverse('mfs:index'))
        hunt = GiftHunt.objects.get(user=self.user)
        self.assertEqual(len(hunt.spots), hunt_rules.TOTAL)
        self.assertTrue(set(hunt_rules.PAGES) <= set(hunt.spots))

    def test_gift_on_page_is_collected_once(self):
        token = self.token_on(reverse('mfs:index'))
        self.assertTrue(token)
        self.assertRegex(self.client.get(reverse('mfs:index')).content.decode(), r'data-x="0\.\d+"')  # точка, не запятая

        data = self.collect(token).json()
        self.assertEqual((data['status'], data['found']), ('success', 1))
        self.assertEqual(self.collect(token).json()['found'], 1)  # повторное нажатие не считается
        self.assertEqual(GiftHunt.objects.get(user=self.user).found_count, 1)

        # Счётчик в шапке показывает находку, а найденная коробочка больше не появляется
        # (в тестовой базе мало страниц, поэтому на главной может лежать следующий подарок)
        response = self.client.get(reverse('mfs:index'))
        self.assertContains(response, '<span data-gift-count>1</span>/25', html=False)
        self.assertNotIn(token, response.content.decode())

    def test_gifts_come_in_different_wrappings(self):
        # Коробочка на странице — в расцветке по номеру подарка (расцветки идут по кругу)
        request = self.client.get(reverse('mfs:index')).wsgi_request
        index = signing.loads(hunt_rules.box_for(request)['token'], salt=hunt_rules.TOKEN_SALT)['i']
        look = hunt_rules.LOOKS[index % len(hunt_rules.LOOKS)]
        self.assertContains(self.client.get(reverse('mfs:index')), f'data-look="{look}"')

        # У каждого приза на странице ивента своя бумага, а полученные отмечены на полосе прогресса
        GiftHunt.objects.filter(user=self.user).update(found_count=12)
        response = self.client.get(reverse('mfs:gift_hunt'))
        self.assertEqual([r['look'] for r in response.context['rewards']], list(hunt_rules.LOOKS))
        self.assertEqual(response.content.decode().count('gift-hunt-bar-mark is-done'), 2)  # за 5 и за 10

    def test_frame_and_background_are_chosen_in_profile(self):
        self.client.get(reverse('mfs:index'))
        # Пока ничего не получено: выбора оформления нет, и «зимнее» через форму не поставить
        self.assertNotContains(self.client.get(reverse('mfs:profile')), 'id="profileDecor"')
        self.client.post(reverse('mfs:profile'), {'avatar_frame': 'winter', 'card_bg': 'winter'})
        self.assertFalse(Profile.objects.get(user=self.user).winter_frame)

        GiftHunt.objects.filter(user=self.user).update(found_count=25)
        response = self.client.get(reverse('mfs:profile'))
        self.assertContains(response, 'id="profileDecor"')
        self.assertContains(response, 'name="avatar_frame" value="winter"')

        self.client.post(reverse('mfs:profile'), {'avatar_frame': 'winter', 'card_bg': 'winter'})
        self.assertTrue(Profile.objects.get(user=self.user).winter_frame)
        self.assertTrue(GiftHunt.objects.get(user=self.user).show_profile_bg)
        self.client.post(reverse('mfs:profile'), {'avatar_frame': 'none', 'card_bg': 'none'})
        self.assertFalse(Profile.objects.get(user=self.user).winter_frame)
        self.assertFalse(GiftHunt.objects.get(user=self.user).show_profile_bg)

        # Значок — в статистике, и виден, даже если статистику скрыли
        Profile.objects.filter(user=self.user).update(hide_stats=True)
        response = self.client.get(reverse('mfs:user_profile', args=[self.user.username]))
        self.assertContains(response, 'profile-stat-badges')
        self.assertContains(response, hunt_rules.BADGE_TITLE)
        self.assertNotContains(response, 'Участник с')

    def test_forged_or_foreign_token_is_rejected(self):
        self.client.get(reverse('mfs:index'))
        self.assertEqual(self.collect('fake').status_code, 400)
        foreign = signing.dumps({'u': self.other.pk, 'i': 0}, salt=hunt_rules.TOKEN_SALT)
        self.assertEqual(self.collect(foreign).status_code, 400)
        self.assertEqual(GiftHunt.objects.get(user=self.user).found_count, 0)

    def test_collect_needs_login_and_running_event(self):
        token = self.token_on(reverse('mfs:index'))
        self.client.logout()
        self.assertEqual(self.collect(token).status_code, 401)

        self.client.force_login(self.user)
        with override_settings(GIFT_HUNT_END=NOW - timedelta(minutes=1)):
            self.assertEqual(self.collect(token).status_code, 400)

    def test_last_gift_gives_frame_and_badge(self):
        self.client.get(reverse('mfs:index'))
        hunt = GiftHunt.objects.get(user=self.user)
        last = hunt.spots.index('index')
        hunt.found = [i for i in range(len(hunt.spots)) if i != last]  # не найден только один подарок на главной
        hunt.found_count = 24
        hunt.save()

        data = self.collect(self.token_on(reverse('mfs:index'))).json()
        self.assertEqual(data['found'], 25)
        self.assertIn('рамка', data['reward'])
        self.assertTrue(Profile.objects.get(user=self.user).winter_frame)

        response = self.client.get(reverse('mfs:user_profile', args=['alice']))
        self.assertContains(response, hunt_rules.BADGE_TITLE)
        self.assertContains(response, 'has-winter-frame')
        self.assertContains(response, 'has-winter-bg')
        self.assertContains(response, 'data-profile-snow')
        self.assertContains(response, 'data-profile-snow-toggle')  # кнопка «Выключить снег» на баннере

        # Рамку и фон можно снять на странице ивента, значок остаётся
        self.client.post(reverse('mfs:gift_hunt_settings'), {'snow': 'on'})
        response = self.client.get(reverse('mfs:user_profile', args=['alice']))
        self.assertNotContains(response, 'has-winter-frame')
        self.assertNotContains(response, 'has-winter-bg')
        self.assertContains(response, 'data-profile-snow')
        self.assertContains(response, hunt_rules.BADGE_TITLE)

    def test_locked_rewards_cannot_be_switched_on(self):
        self.client.get(reverse('mfs:index'))
        GiftHunt.objects.filter(user=self.user).update(show_profile_bg=False, show_profile_snow=False)
        self.client.post(reverse('mfs:gift_hunt_settings'), {'bg': 'on', 'snow': 'on', 'frame': 'on'})
        hunt = GiftHunt.objects.get(user=self.user)
        self.assertFalse(hunt.show_profile_bg or hunt.show_profile_snow)
        self.assertFalse(Profile.objects.get(user=self.user).winter_frame)

    def test_rewards_stay_wrapped_until_enough_gifts_then_open(self):
        self.client.get(reverse('mfs:index'))
        GiftHunt.objects.filter(user=self.user).update(found_count=7)
        response = self.client.get(reverse('mfs:gift_hunt'))
        html = response.content.decode()
        # Закрытые награды не показывают название — только прогресс на ярлыке
        self.assertIn('<b>5</b>/5', html)
        self.assertIn('<b>7</b>/10', html)
        self.assertNotIn('Снегопад в профиле</h3>', html)
        self.assertEqual([r['state'] for r in response.context['rewards']], ['ready', 'locked', 'locked', 'locked'])

        locked = self.client.post(reverse('mfs:gift_hunt_open', args=['coupon']), headers={'x-requested-with': 'XMLHttpRequest'})
        self.assertEqual(locked.status_code, 400)
        self.client.post(reverse('mfs:gift_hunt_open', args=['bg']))
        self.client.post(reverse('mfs:gift_hunt_open', args=['bg']))  # повторно ничего не дублирует
        self.assertEqual(GiftHunt.objects.get(user=self.user).opened, ['bg'])
        response = self.client.get(reverse('mfs:gift_hunt'))
        self.assertEqual(response.context['rewards'][0]['state'], 'opened')
        self.assertEqual(self.client.post(reverse('mfs:gift_hunt_open', args=['nope'])).status_code, 400)

    def test_coupon_takes_20_percent_off_most_expensive_game_once(self):
        self.client.get(reverse('mfs:index'))
        GiftHunt.objects.filter(user=self.user).update(found_count=10)
        self.ajax_add(self.game)   # 50 после скидки
        self.ajax_add(self.game2)  # 300

        self.client.post(reverse('mfs:gift_coupon_toggle'))
        response = self.client.get(reverse('mfs:cart_detail'))
        self.assertEqual(response.context['coupon_game'], self.game2)
        self.assertEqual(response.context['total_price'], Decimal('290.00'))  # 350 − 60
        # Стоимость — полная цена, скидка игры и купон вычитаются из неё: 400 − 50 − 60 = 290
        self.assertEqual(response.context['full_price'], Decimal('400'))
        self.assertEqual(response.context['total_discount'], Decimal('50'))

        self.client.post(reverse('mfs:checkout'))
        self.assertEqual(UserLibrary.objects.get(user=self.user, game=self.game2).price_paid, Decimal('240.00'))
        self.assertEqual(UserLibrary.objects.get(user=self.user, game=self.game).price_paid, Decimal('50.00'))
        self.assertIsNotNone(GiftHunt.objects.get(user=self.user).coupon_used_at)
        self.assertFalse(hunt_rules.coupon_available(self.user))

    def test_coupon_without_paid_games_shows_error(self):
        self.client.get(reverse('mfs:index'))
        GiftHunt.objects.filter(user=self.user).update(found_count=10)
        free = Game.objects.create(author=self.other, title='Free', price=Decimal('0'))
        self.ajax_add(free)
        response = self.client.post(reverse('mfs:gift_coupon_toggle'), follow=True)
        self.assertContains(response, 'Купон действует только на платные игры')
        self.assertFalse(self.client.session.get('gift_coupon'))
        self.assertFalse(response.context['coupon_applied'])

        # Платную игру добавили — купон включается с первого нажатия
        self.ajax_add(self.game2)
        response = self.client.post(reverse('mfs:gift_coupon_toggle'), follow=True)
        self.assertEqual(response.context['coupon_game'], self.game2)

    def test_coupon_after_removing_paid_game_explains_instead_of_silently_switching_off(self):
        self.client.get(reverse('mfs:index'))
        GiftHunt.objects.filter(user=self.user).update(found_count=10)
        self.ajax_add(self.game2)
        self.client.post(reverse('mfs:gift_coupon_toggle'))
        self.client.post(reverse('mfs:remove_from_cart', args=[self.game2.pk]))
        self.ajax_add(Game.objects.create(author=self.other, title='Free', price=Decimal('0')))
        # Купон в корзине не виден, хотя флаг в сессии остался: «Применить» объясняет, почему нельзя
        response = self.client.post(reverse('mfs:gift_coupon_toggle'), follow=True)
        self.assertContains(response, 'Купон действует только на платные игры')

    def test_coupon_needs_ten_gifts(self):
        self.client.get(reverse('mfs:index'))
        GiftHunt.objects.filter(user=self.user).update(found_count=9)
        self.ajax_add(self.game2)
        self.client.post(reverse('mfs:gift_coupon_toggle'))
        response = self.client.get(reverse('mfs:cart_detail'))
        self.assertFalse(response.context['coupon_available'])
        self.assertEqual(response.context['total_price'], Decimal('300'))

    def test_hint_after_two_days_without_finds(self):
        self.client.get(reverse('mfs:index'))
        self.assertNotContains(self.client.get(reverse('mfs:gift_hunt')), 'Давно ничего не находили')
        GiftHunt.objects.filter(user=self.user).update(started_at=timezone.now() - timedelta(days=3))
        self.assertContains(self.client.get(reverse('mfs:gift_hunt')), 'Давно ничего не находили')

    def test_guest_sees_gift_on_home_page_that_leads_to_login(self):
        self.client.logout()
        response = self.client.get(reverse('mfs:index'))
        self.assertContains(response, 'class="gift-hunt-box"')
        self.assertContains(response, 'data-login=')
        self.assertFalse(GiftHunt.objects.exists())
        self.assertContains(self.client.get(reverse('mfs:gift_hunt')), 'Войти и участвовать')


class GiftHuntOffSeasonTests(StoreTestCase):
    def test_no_counter_or_gifts_outside_event(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('mfs:index'))
        self.assertNotContains(response, 'gift-hunt-counter')
        self.assertNotContains(response, 'class="gift-hunt-box"')
        self.assertFalse(GiftHunt.objects.exists())

    def test_event_page_opens_after_event(self):
        response = self.client.get(reverse('mfs:gift_hunt'))
        self.assertContains(response, 'Охота за подарками')
        self.assertContains(response, 'ивент завершён')
