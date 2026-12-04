"""Корзина и покупка."""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from ..models import Friendship, Game, Genre, Gift, ScheduledTasksMiddleware, UserLibrary, Wishlist, deliver_due_gifts
from .base import StoreTestCase


class CartTests(StoreTestCase):
    def test_get_never_changes_cart_or_buys(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('mfs:add_to_cart', args=[self.game.pk])).status_code, 405)

        self.ajax_add(self.game)
        self.assertEqual(self.client.get(reverse('mfs:remove_from_cart', args=[self.game.pk])).status_code, 405)
        self.client.get(reverse('mfs:checkout'))
        self.assertFalse(self.user.purchased_games.exists())

    def test_anonymous_ajax_add_gets_401(self):
        self.assertEqual(self.ajax_add(self.game).status_code, 401)

    def test_add_unknown_game_is_404(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(reverse('mfs:add_to_cart', args=[9999])).status_code, 404)

    def test_owned_game_is_not_added(self):
        self.client.force_login(self.user)
        self.game.owners.add(self.user)
        self.assertEqual(self.ajax_add(self.game).json(), {'status': 'owned', 'cart_count': 0})

    def test_foreign_referer_is_not_followed(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse('mfs:add_to_cart', args=[self.game.pk]), headers={'referer': 'https://evil.example/'}
        )
        self.assertRedirects(response, reverse('mfs:index'), fetch_redirect_response=False)

    def test_cart_shows_genres_as_chips(self):
        genres = [Genre.objects.create(name=name, slug=slug) for name, slug in
                  (('Шутер', 'shooter'), ('Экшен', 'action'), ('Сложная', 'hard'))]
        self.game.genres.set(genres)
        self.client.force_login(self.user)
        self.ajax_add(self.game)
        response = self.client.get(reverse('mfs:cart_detail'))
        # Две плашки-ссылки в каталог и «+1» вместо остальных — как в рекомендациях
        self.assertContains(response, f'href="{reverse("mfs:catalog")}?genre=shooter" class="chip"')
        self.assertContains(response, '>+1</a>')
        self.assertContains(response, '<h2>Ваш заказ</h2>')

    def test_checkout_then_remove_keeps_library_consistent(self):
        self.client.force_login(self.user)
        self.ajax_add(self.game)
        self.assertEqual(self.client.get(reverse('mfs:cart_detail')).context['total_price'], Decimal('50.00'))

        self.client.post(reverse('mfs:checkout'))
        self.assertTrue(self.user.purchased_games.filter(pk=self.game.pk).exists())
        self.assertTrue(UserLibrary.objects.filter(user=self.user, game=self.game).exists())
        self.assertEqual(self.client.session['cart'], {})

        response = self.client.get(reverse('mfs:game_detail', args=[self.game.pk]))
        self.assertIn(self.game.pk, response.context['owned_game_ids'])

        self.client.post(reverse('mfs:remove_from_library', args=[self.game.pk]))
        self.assertFalse(UserLibrary.objects.filter(user=self.user, game=self.game).exists())


class GiftTests(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        Friendship.objects.create(sender=self.user.profile, receiver=self.other.profile, status=Friendship.Status.ACCEPTED)
        self.url = reverse('mfs:gift_game', args=[self.game.pk])

    def test_gift_goes_to_friend_library_and_wishlist(self):
        Wishlist.objects.create(user=self.other).games.add(self.game)
        response = self.client.post(self.url, {'friend': self.other.pk, 'message': '  С днём рождения!  '})
        self.assertRedirects(response, reverse('mfs:game_detail', args=[self.game.pk]))
        self.assertTrue(self.game.owners.filter(pk=self.other.pk).exists())
        self.assertTrue(UserLibrary.objects.filter(user=self.other, game=self.game).exists())
        self.assertFalse(Wishlist.objects.get(user=self.other).games.exists())
        gift = Gift.objects.get()
        self.assertEqual((gift.sender, gift.receiver, gift.message, gift.seen), (self.user, self.other, 'С днём рождения!', False))
        # Даритель игру не получает
        self.assertFalse(self.game.owners.filter(pk=self.user.pk).exists())

    def test_only_friends_paid_games_and_not_twice(self):
        stranger = User.objects.create_user('carol', password='Str0ng-pass-123')
        self.client.post(self.url, {'friend': stranger.pk})
        self.client.post(self.url, {'friend': 'abc'})
        free = Game.objects.create(author=self.other, title='Free', price=0)
        self.client.post(reverse('mfs:gift_game', args=[free.pk]), {'friend': self.other.pk})
        self.assertFalse(Gift.objects.exists())

        # Заявка в друзья ещё не принята — тоже нельзя
        Friendship.objects.create(sender=self.user.profile, receiver=stranger.profile)
        self.client.post(self.url, {'friend': stranger.pk})
        self.assertFalse(Gift.objects.exists())

        self.game.owners.add(self.other)
        self.client.post(self.url, {'friend': self.other.pk})
        self.assertFalse(Gift.objects.exists())

    def test_gift_needs_login_and_post(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.client.logout()
        self.client.post(self.url, {'friend': self.other.pk})
        self.assertFalse(Gift.objects.exists())

    def test_game_page_lists_friends_and_marks_owners(self):
        detail = reverse('mfs:game_detail', args=[self.game.pk])
        response = self.client.get(detail)
        self.assertContains(response, 'id="giftDialog"')
        self.assertContains(response, f'name="friend" value="{self.other.pk}" required')

        self.game.owners.add(self.other)
        response = self.client.get(detail)
        self.assertContains(response, 'Уже есть')
        self.assertContains(response, f'name="friend" value="{self.other.pk}" disabled')

        free = Game.objects.create(author=self.other, title='Free', price=0)
        self.assertNotContains(self.client.get(reverse('mfs:game_detail', args=[free.pk])), 'id="giftOpen"')
        self.client.logout()
        self.assertNotContains(self.client.get(detail), 'id="giftOpen"')

    def test_receiver_sees_gift_popup_on_any_page_until_closed(self):
        self.client.post(self.url, {'friend': self.other.pk, 'message': 'Держи'})
        gift = Gift.objects.get()
        self.client.force_login(self.other)
        # Окно появляется на любой странице, а не только в библиотеке
        response = self.client.get(reverse('mfs:index'))
        self.assertContains(response, 'id="giftPopup"')
        self.assertContains(response, 'Вам подарили игру!')
        self.assertContains(response, f'data-gift-id="{gift.pk}"')
        self.assertContains(response, '«Держи»')

        response = self.client.get(reverse('mfs:library'))
        self.assertContains(response, 'id="giftPopup"')
        self.assertContains(response, '<dt>Подарок от</dt>')

        # Чужой подарок отметить нельзя, свой — можно; после этого окно больше не показывается
        self.client.force_login(self.user)
        self.client.post(reverse('mfs:gifts_seen'), {'ids': [gift.pk]})
        self.assertFalse(Gift.objects.get().seen)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse('mfs:gifts_seen')).status_code, 405)
        self.client.post(reverse('mfs:gifts_seen'), {'ids': [gift.pk, 'x']})
        self.assertTrue(Gift.objects.get().seen)
        self.assertNotContains(self.client.get(reverse('mfs:index')), 'id="giftPopup"')
        self.assertContains(self.client.get(reverse('mfs:library')), '<dt>Подарок от</dt>')


class ScheduledGiftTests(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        Friendship.objects.create(sender=self.user.profile, receiver=self.other.profile, status=Friendship.Status.ACCEPTED)
        self.url = reverse('mfs:gift_game', args=[self.game.pk])
        self.when = timezone.localtime() + timedelta(days=1)

    def schedule(self, when=None):
        when = when or self.when
        return self.client.post(self.url, {'friend': self.other.pk, 'deliver_at': when.strftime('%Y-%m-%dT%H:%M')})

    def test_scheduled_gift_waits_until_its_time(self):
        response = self.schedule()
        self.assertRedirects(response, reverse('mfs:game_detail', args=[self.game.pk]))
        gift = Gift.objects.get()
        self.assertFalse(gift.delivered)
        self.assertEqual(gift.price, self.game.discounted_price)
        self.assertFalse(self.game.owners.filter(pk=self.other.pk).exists())

        # Получатель пока ничего не видит
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse('mfs:index')), 'id="giftPopup"')

        deliver_due_gifts(timezone.now())
        gift.refresh_from_db()
        self.assertFalse(gift.delivered)

        deliver_due_gifts(timezone.now() + timedelta(days=2))
        gift.refresh_from_db()
        self.assertTrue(gift.delivered)
        self.assertEqual(UserLibrary.objects.get(user=self.other, game=self.game).price_paid, self.game.discounted_price)
        self.assertContains(self.client.get(reverse('mfs:index')), 'id="giftPopup"')

    def test_middleware_delivers_due_gifts(self):
        self.schedule()
        Gift.objects.update(deliver_at=timezone.now() - timedelta(minutes=1))
        cache.delete(ScheduledTasksMiddleware.CACHE_KEY)
        self.client.get(reverse('mfs:index'))
        self.assertTrue(Gift.objects.get().delivered)
        self.assertTrue(self.game.owners.filter(pk=self.other.pk).exists())

    def test_past_or_too_far_date_is_refused(self):
        self.schedule(timezone.localtime() - timedelta(hours=1))
        self.schedule(timezone.localtime() + timedelta(days=400))
        self.client.post(self.url, {'friend': self.other.pk, 'deliver_at': 'завтра'})
        self.assertFalse(Gift.objects.exists())

    def test_game_page_shows_scheduled_gift_and_blocks_second_one(self):
        self.schedule()
        response = self.client.get(reverse('mfs:game_detail', args=[self.game.pk]))
        self.assertContains(response, 'bob получит')
        self.assertContains(response, 'Уже запланирован')
        self.assertContains(response, f'name="friend" value="{self.other.pk}" disabled')

        self.schedule(self.when + timedelta(hours=1))
        self.client.post(self.url, {'friend': self.other.pk})
        self.assertEqual(Gift.objects.count(), 1)

    def test_only_sender_can_cancel_before_delivery(self):
        self.schedule()
        gift = Gift.objects.get()
        cancel = reverse('mfs:gift_cancel', args=[gift.pk])

        self.client.force_login(self.other)
        self.assertEqual(self.client.post(cancel).status_code, 404)

        self.client.force_login(self.user)
        self.assertRedirects(self.client.post(cancel), reverse('mfs:game_detail', args=[self.game.pk]))
        self.assertFalse(Gift.objects.exists())

    def test_gift_is_cancelled_if_friend_already_has_the_game(self):
        self.schedule()
        self.game.owners.add(self.other)
        deliver_due_gifts(timezone.now() + timedelta(days=2))
        self.assertFalse(Gift.objects.exists())
