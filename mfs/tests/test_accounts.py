"""Вход, профиль, настройки и приватность."""
import importlib
import re
from datetime import timedelta

from allauth.socialaccount.models import SocialAccount
from django.apps import apps
from django.contrib.auth.models import User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from ..models import (
    Block, FavoriteGame, FriendNickname, Friendship, Genre, Gift, News, Profile, ProfileComment, Review,
    UserLibrary, Wishlist,
)
from .base import make_png, StoreTestCase


class AuthTests(StoreTestCase):
    def test_register_logs_user_in_and_creates_profile(self):
        response = self.client.post(reverse('mfs:register'), {
            'username': 'newbie', 'password1': 'Str0ng-pass-123', 'password2': 'Str0ng-pass-123',
        })
        self.assertRedirects(response, reverse('mfs:index'))
        self.assertTrue(Profile.objects.filter(user__username='newbie').exists())
        self.assertEqual(int(self.client.session['_auth_user_id']), User.objects.get(username='newbie').pk)

    def test_login_honours_safe_next_only(self):
        data = {'username': 'alice', 'password': 'Str0ng-pass-123'}
        response = self.client.post(reverse('mfs:login') + '?next=/library/', data)
        self.assertRedirects(response, '/library/')

        self.client.logout()
        response = self.client.post(reverse('mfs:login') + '?next=https://evil.example/', data)
        self.assertRedirects(response, reverse('mfs:index'))

    def test_other_google_account_link_opens_account_chooser(self):
        from allauth.socialaccount.models import SocialApp
        SocialApp.objects.create(provider='google', name='Google', client_id='id', secret='secret')
        for name in ('mfs:login', 'mfs:register'):
            self.assertContains(self.client.get(reverse(name)), 'Другой аккаунт Google')

        # Ссылка ведёт в Google с просьбой показать выбор аккаунта
        response = self.client.get(reverse('google_login') + '?auth_params=prompt%3Dselect_account')
        self.assertEqual(response.status_code, 302)
        self.assertIn('prompt=select_account', response['Location'])
        self.assertNotIn('prompt=', self.client.get(reverse('google_login'))['Location'])

    def test_logout_requires_post(self):
        self.client.force_login(self.user)
        self.client.get(reverse('mfs:logout'))
        self.assertIn('_auth_user_id', self.client.session)
        self.client.post(reverse('mfs:logout'))
        self.assertNotIn('_auth_user_id', self.client.session)


class ProfileAndSettingsTests(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def post_settings(self, **data):
        return self.client.post(reverse('mfs:settings'), data)

    def test_other_profile_tabs_and_friend_roles(self):
        admin = User.objects.create_superuser('root', password='Str0ng-pass-123')
        Friendship.objects.create(sender=self.other.profile, receiver=admin.profile, status=Friendship.Status.ACCEPTED)
        response = self.client.get(reverse('mfs:user_profile', args=['bob']))
        # «Профиль» — вкладка этого пользователя, а не переход в свой профиль
        self.assertContains(response, 'href="#profile" class="settings-nav-link" data-tab="profile"')
        self.assertContains(response, 'class="activity-cover-2"')
        self.assertContains(response, '#role-creator"></use></svg>Создатель</p>')

        Friendship.objects.create(sender=self.user.profile, receiver=admin.profile, status=Friendship.Status.ACCEPTED)
        self.assertContains(self.client.get(reverse('mfs:profile')), '#role-creator"></use></svg>Создатель</p>')

    def test_own_profile_shows_incoming_and_outgoing_requests(self):
        admin = User.objects.create_superuser('root', password='Str0ng-pass-123')
        Friendship.objects.create(sender=admin.profile, receiver=self.user.profile)
        Friendship.objects.create(sender=self.user.profile, receiver=self.other.profile)
        response = self.client.get(reverse('mfs:profile'))
        # Входящая заявка ведёт в профиль отправителя и показывает его роль
        self.assertContains(response, f'href="{reverse("mfs:user_profile", args=["root"])}" class="activity-item-link"')
        self.assertContains(response, '#role-creator"></use></svg>Создатель</p>')
        # Исходящая — роль получателя (bob — автор игр, поэтому «Разработчик»)
        self.assertContains(response, '#role-developer"></use></svg>Разработчик</p>')

    def test_profile_page_edits_nickname_and_bio(self):
        response = self.client.post(reverse('mfs:profile'), {'username': 'alice2', 'bio': '  Люблю инди  '})
        self.assertRedirects(response, reverse('mfs:profile'))
        self.user.refresh_from_db()
        self.assertEqual((self.user.username, self.user.profile.bio), ('alice2', 'Люблю инди'))

        # Занятый или недопустимый ник не сохраняется — те же проверки, что в настройках
        for bad in ('BOB', 'a/b', 'x' * 25, ''):
            self.client.post(reverse('mfs:profile'), {'username': bad, 'bio': 'new'})
            self.user.refresh_from_db()
            self.assertEqual(self.user.username, 'alice2', bad)
            self.assertEqual(self.user.profile.bio, 'Люблю инди', bad)

    def test_rejects_taken_and_unsafe_usernames(self):
        for username in ('BOB', '<img src=x onerror=alert(1)>', 'a/b', '', 'x' * 25):
            response = self.post_settings(form='profile', username=username)
            self.assertEqual(response.status_code, 400, username)
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, 'alice')

    def test_rejects_bad_email_and_saves_valid_data(self):
        self.assertEqual(self.post_settings(form='profile', username='alice', email='nope').status_code, 400)
        self.assertEqual(self.post_settings(form='profile', username='alice2', email='a@b.co', bio='hi').status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual((self.user.username, self.user.email, self.user.profile.bio), ('alice2', 'a@b.co', 'hi'))

    def test_rejects_fake_image_and_accepts_real_one(self):
        fake = SimpleUploadedFile('evil.png', b'<script>alert(1)</script>', content_type='image/png')
        self.assertEqual(self.post_settings(form='profile', username='alice', avatar=fake).status_code, 400)
        self.assertFalse(self.user.profile.avatar)

        self.assertEqual(self.post_settings(form='profile', username='alice', avatar=make_png()).status_code, 200)
        self.user.profile.refresh_from_db()
        self.assertTrue(self.user.profile.avatar)

    def test_accent_color_must_be_hex(self):
        self.post_settings(form='appearance', accent_color='red;}body{display:none')
        self.assertEqual(Profile.objects.get(user=self.user).accent_color, '#625ff0')
        self.post_settings(form='appearance', accent_color='#10b981')
        self.assertEqual(Profile.objects.get(user=self.user).accent_color, '#10b981')

    def test_migration_darkens_only_old_default_accent(self):
        migration = importlib.import_module('mfs.migrations.0044_gift_wrap_and_accent')
        Profile.objects.filter(user=self.user).update(accent_color='#6865F2')
        Profile.objects.filter(user=self.other).update(accent_color='#10b981')
        migration.darken_default_accent(apps, None)
        self.assertEqual(Profile.objects.get(user=self.user).accent_color, '#625ff0')
        self.assertEqual(Profile.objects.get(user=self.other).accent_color, '#10b981')

    def test_password_validators_apply(self):
        response = self.post_settings(
            form='password', old_password='Str0ng-pass-123', new_password='12345678', confirm_password='12345678'
        )
        self.assertEqual(response.status_code, 400)

    def test_privacy_settings(self):
        target = self.other.profile
        url = reverse('mfs:user_profile', args=['bob'])

        self.assertIs(self.client.get(url).context['show_library'], True)

        target.show_library = False
        target.save()
        self.assertIs(self.client.get(url).context['show_library'], False)

        target.profile_visibility = 'friends'
        target.save()
        self.assertTrue(self.client.get(url).context['restricted'])

        Friendship.objects.create(sender=self.user.profile, receiver=target, status=Friendship.Status.ACCEPTED)
        self.assertNotIn('restricted', self.client.get(url).context)

    def test_private_profile_hidden_from_search_and_requests(self):
        search = reverse('mfs:friends_search') + '?q=bo'
        self.assertEqual(len(self.client.get(search).json()['users']), 1)

        Profile.objects.filter(user=self.other).update(profile_visibility='private')
        self.assertEqual(self.client.get(search).json()['users'], [])
        response = self.client.post(reverse('mfs:friend_request'), {'username': 'bob'})
        self.assertEqual(response.status_code, 400)

    def test_reduce_motion_is_saved_and_applied_to_pages(self):
        self.assertNotContains(self.client.get(reverse('mfs:index')), 'data-motion')
        self.post_settings(form='appearance', reduce_motion='on')
        self.assertContains(self.client.get(reverse('mfs:index')), 'data-motion="reduced"')

    def test_hints_are_shown_and_can_be_turned_off(self):
        response = self.client.get(reverse('mfs:profile'))
        self.assertContains(response, 'class="hint"')
        self.assertNotContains(response, 'data-hints="off"')

        self.post_settings(form='appearance', accent_color='#10b981')  # подсказки не отмечены
        self.assertFalse(Profile.objects.get(user=self.user).show_hints)
        self.assertContains(self.client.get(reverse('mfs:index')), 'data-hints="off"')

        self.post_settings(form='appearance', show_hints='on')
        self.assertTrue(Profile.objects.get(user=self.user).show_hints)

    def test_liquid_glass_design_can_be_switched_on_and_off(self):
        # По умолчанию обычный дизайн: атрибута нет, тумблер выключен
        response = self.client.get(reverse('mfs:settings'))
        self.assertNotContains(response, 'data-design="glass"')
        self.assertContains(response, 'id="liquidGlassToggle" class="settings-toggle" >')

        self.post_settings(form='appearance', show_hints='on', liquid_glass='on')
        self.assertEqual(Profile.objects.get(user=self.user).design, Profile.Design.GLASS)
        self.assertContains(self.client.get(reverse('mfs:index')), 'data-design="glass"')

        # Выключенный тумблер возвращает обычный дизайн, остальные настройки не трогает
        self.post_settings(form='appearance', show_hints='on')
        profile = Profile.objects.get(user=self.user)
        self.assertEqual(profile.design, Profile.Design.DEFAULT)
        self.assertTrue(profile.show_hints)
        self.assertNotContains(self.client.get(reverse('mfs:index')), 'data-design="glass"')

    def test_catalog_uses_saved_sort_unless_url_overrides_it(self):
        self.post_settings(form='catalog', default_catalog_sort='title')
        url = reverse('mfs:catalog')
        self.assertEqual(self.client.get(url).context['sort'], 'title')
        self.assertEqual(self.client.get(url, {'sort': 'discount'}).context['sort'], 'discount')

        self.post_settings(form='catalog', default_catalog_sort='<script>')
        self.assertEqual(Profile.objects.get(user=self.user).default_catalog_sort, 'title')

    def test_catalog_can_hide_owned_games_and_counts_follow(self):
        genre = Genre.objects.create(name='Экшен', slug='action')
        self.game.genres.add(genre)
        self.game2.genres.add(genre)
        self.game.owners.add(self.user)
        url = reverse('mfs:catalog')

        self.assertEqual(self.client.get(url).context['page'].paginator.count, 2)

        self.post_settings(form='catalog', default_catalog_sort='new', hide_owned_in_catalog='on')
        response = self.client.get(url)
        self.assertEqual([g.title for g in response.context['page']], ['Beta'])
        self.assertEqual(response.context['category_options'][0]['count'], 1)
        self.assertEqual(response.context['genres'].get().games_count, 1)
        self.assertContains(response, 'Купленные игры скрыты')

    def test_wishlist_can_be_hidden_separately_from_library(self):
        Wishlist.objects.create(user=self.other).games.add(self.game)
        url = reverse('mfs:user_profile', args=['bob'])
        self.assertEqual(len(self.client.get(url).context['wishlist_games']), 1)

        Profile.objects.filter(user=self.other).update(show_wishlist=False)
        response = self.client.get(url)
        self.assertEqual(len(response.context['wishlist_games']), 0)
        self.assertIs(response.context['show_library'], True)

    def test_closed_friend_requests_still_allow_answering_theirs(self):
        Profile.objects.filter(user=self.other).update(allow_friend_requests=False)
        request_url = reverse('mfs:friend_request')

        self.assertEqual(self.client.post(request_url, {'username': 'bob'}).status_code, 400)
        self.assertFalse(Friendship.objects.exists())
        search = self.client.get(reverse('mfs:friends_search') + '?q=bo').json()
        self.assertEqual(search['users'][0]['state'], 'closed')
        self.assertContains(self.client.get(reverse('mfs:user_profile', args=['bob'])), 'Не принимает заявки')

        Friendship.objects.create(sender=self.other.profile, receiver=self.user.profile)
        self.assertEqual(self.client.post(request_url, {'username': 'bob'}).status_code, 200)
        self.assertEqual(Friendship.objects.get().status, Friendship.Status.ACCEPTED)

    def test_private_mode_keeps_new_privacy_choices(self):
        self.post_settings(form='privacy', profile_visibility='private')
        profile = Profile.objects.get(user=self.user)
        self.assertTrue(profile.show_wishlist)
        self.assertTrue(profile.allow_friend_requests)

    def test_logout_others_ends_only_my_other_sessions(self):
        mine = Client()
        mine.force_login(self.user)
        theirs = Client()
        theirs.force_login(self.other)

        response = self.post_settings(form='logout_others')
        self.assertIn('1', response.json()['message'])

        self.assertEqual(mine.get(reverse('mfs:profile')).status_code, 302)
        self.assertEqual(self.client.get(reverse('mfs:profile')).status_code, 200)
        self.assertEqual(theirs.get(reverse('mfs:profile')).status_code, 200)

    def test_settings_lists_devices_and_ends_one_session(self):
        phone = Client(HTTP_USER_AGENT='Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36')
        phone.post(reverse('mfs:login'), {'username': 'alice', 'password': 'Str0ng-pass-123'})
        phone.get(reverse('mfs:profile'))

        devices = self.client.get(reverse('mfs:settings')).context['devices']
        self.assertEqual(len(devices), 2)
        self.assertTrue(devices[0]['current'])
        other = devices[1]
        self.assertEqual((other['name'], other['is_mobile']), ('Chrome • Android', True))
        self.assertIsNotNone(other['started'])
        # Ключ сессии в страницу не попадает — только его хеш
        self.assertNotIn(phone.session.session_key, self.client.get(reverse('mfs:settings')).content.decode())

        self.assertEqual(self.post_settings(form='logout_device', device=other['id']).status_code, 200)
        self.assertEqual(phone.get(reverse('mfs:profile')).status_code, 302)
        self.assertEqual(self.post_settings(form='logout_device', device=other['id']).status_code, 404)
        # Свой текущий сеанс так не завершить
        self.post_settings(form='logout_device', device=devices[0]['id'])
        self.assertEqual(self.client.get(reverse('mfs:profile')).status_code, 200)

    def test_old_sessions_without_device_are_grouped(self):
        from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY
        from django.contrib.sessions.backends.db import SessionStore
        for _ in range(3):
            old = SessionStore()
            old.update({SESSION_KEY: str(self.user.pk), BACKEND_SESSION_KEY: 'mfs.security.RateLimitedModelBackend',
                        HASH_SESSION_KEY: self.user.get_session_auth_hash()})
            old.create()

        devices = self.client.get(reverse('mfs:settings')).context['devices']
        self.assertEqual([d.get('legacy_count') for d in devices], [None, 3])
        self.assertEqual(self.post_settings(form='logout_device', device='legacy').status_code, 200)
        self.assertEqual(len(self.client.get(reverse('mfs:settings')).context['devices']), 1)

    def test_user_agent_names(self):
        from ..sessions import describe_user_agent
        self.assertEqual(describe_user_agent('Mozilla/5.0 (Windows NT 10.0) Chrome/130.0 Safari/537.36 Edg/130.0')[0], 'Edge • Windows')
        self.assertEqual(describe_user_agent('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Version/17.0 Mobile Safari/604.1'), ('Safari • iPhone', True))
        self.assertEqual(describe_user_agent('Mozilla/5.0 (X11; Linux x86_64; rv:131.0) Firefox/131.0')[0], 'Firefox • Linux')
        self.assertEqual(describe_user_agent('')[0], 'Неизвестное устройство')

    def test_export_contains_my_data_and_downloads_as_file(self):
        Profile.objects.filter(user=self.user).update(bio='hi')
        self.game.owners.add(self.user)
        UserLibrary.objects.create(user=self.user, game=self.game, playtime_seconds=3 * 60)
        Wishlist.objects.create(user=self.user).games.add(self.game2)
        Review.objects.create(user=self.user, game=self.game, rating=5, text='Отлично')
        Friendship.objects.create(sender=self.user.profile, receiver=self.other.profile, status=Friendship.Status.ACCEPTED)

        response = self.client.get(reverse('mfs:export_data'))
        data = response.json()

        self.assertIn('attachment', response['Content-Disposition'])
        self.assertEqual(data['account']['bio'], 'hi')
        self.assertEqual(data['library'][0]['playtime_minutes'], 3)
        self.assertEqual(data['wishlist'], ['Beta'])
        self.assertEqual(data['reviews'][0]['text'], 'Отлично')
        self.assertEqual(data['friends'], ['bob'])
        self.assertNotIn('password', response.content.decode())

    def test_about_section_shows_creators_stats_and_latest_version(self):
        News.objects.create(title='V1.1.0', description='Текст')
        newest = News.objects.create(title='v1.2.0 — большое обновление', description='Текст')
        News.objects.create(title='Обычная новость', description='Текст')
        News.objects.create(title='V9.9.9', description='Текст', is_published=False)

        response = self.client.get(reverse('mfs:settings'))
        self.assertEqual(response.context['site_version']['number'], '1.2.0')
        self.assertEqual(response.context['site_version']['url'], newest.get_absolute_url())
        self.assertEqual(response.context['site_stats'], {'games': 2, 'players': 2})
        self.assertContains(response, 'rttemka31')
        self.assertContains(response, 'Claude')
        self.assertContains(response, 'Версия 1.2.0')

    def test_about_section_works_without_version_news(self):
        response = self.client.get(reverse('mfs:settings'))
        self.assertIsNone(response.context['site_version'])
        self.assertContains(response, 'О сайте')
        self.assertNotContains(response, 'Версия ')

    def test_export_requires_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse('mfs:export_data')).status_code, 302)

    def test_own_profile_shows_real_stats(self):
        UserLibrary.objects.create(user=self.user, game=self.game, playtime_seconds=7 * 3600 + 59 * 60)
        response = self.client.get(reverse('mfs:profile'))
        self.assertEqual((response.context['games_count'], response.context['total_hours']), (1, 8.0))
        self.assertContains(response, '<strong>8</strong>')

    def test_profile_hours_have_tenths(self):
        UserLibrary.objects.create(user=self.user, game=self.game, playtime_seconds=12 * 3600 + 36 * 60)
        self.assertContains(self.client.get(reverse('mfs:profile')), '<strong>12,6</strong>')

    def test_recent_activity_marks_game_with_review(self):
        UserLibrary.objects.create(user=self.user, game=self.game, last_played=timezone.now())
        self.assertNotContains(self.client.get(reverse('mfs:profile')), 'class="activity-review"')

        Review.objects.create(user=self.user, game=self.game, rating=4)
        self.assertContains(self.client.get(reverse('mfs:profile')), 'Отзыв 4</span>')
        # И в чужом профиле — тоже; отзыв другого человека об этой игре не считается
        Review.objects.create(user=self.other, game=self.game, rating=2)
        self.client.force_login(self.other)
        self.assertContains(self.client.get(reverse('mfs:user_profile', args=[self.user.username])), 'Отзыв 4</span>')
        UserLibrary.objects.create(user=self.other, game=self.game, last_played=timezone.now())
        Review.objects.filter(user=self.other).delete()
        self.assertNotContains(self.client.get(reverse('mfs:profile')), 'class="activity-review"')


class PrivacyTests(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.game.owners.add(self.other)
        UserLibrary.objects.create(user=self.other, game=self.game, last_played=timezone.now())
        FavoriteGame.objects.create(user=self.other, game=self.game)
        self.url = reverse('mfs:user_profile', args=['bob'])
        Profile.objects.filter(user=self.other).update(profile_visibility='private', show_library=True)

    def assert_library_hidden(self):
        response = self.client.get(self.url)
        self.assertTrue(response.context['restricted'])
        self.assertNotContains(response, 'Alpha')
        self.assertNotContains(response, 'Недавняя активность')

    def test_private_profile_hides_library_even_if_it_is_allowed(self):
        self.client.force_login(self.user)
        self.assert_library_hidden()

    def test_private_profile_hides_library_from_friends_and_staff(self):
        Friendship.objects.create(
            sender=self.user.profile, receiver=self.other.profile, status=Friendship.Status.ACCEPTED
        )
        self.client.force_login(self.user)
        self.assert_library_hidden()

        self.client.force_login(User.objects.create_superuser('root', password='Str0ng-pass-123'))
        self.assert_library_hidden()

    def test_private_profile_still_shows_role_but_not_bio(self):
        Profile.objects.filter(user=self.other).update(bio='Секретное описание')
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertContains(response, '#role-developer"></use></svg>Разработчик')  # bob — автор игр
        self.assertNotContains(response, 'Секретное описание')

    def test_friend_is_removed_from_their_profile_not_from_the_list(self):
        friendship = Friendship.objects.create(
            sender=self.user.profile, receiver=self.other.profile, status=Friendship.Status.ACCEPTED
        )
        Profile.objects.filter(user=self.other).update(profile_visibility='everyone')
        self.client.force_login(self.user)
        # В профиле друга — меню «Вы друзья ▾» с удалением
        response = self.client.get(self.url)
        self.assertContains(response, f'data-url="{reverse("mfs:friend_remove", args=[friendship.pk])}"')
        # В своём списке друзей кнопки удаления больше нет
        self.assertNotContains(self.client.get(reverse('mfs:profile')), 'data-friend-action="remove" data-id="{}"'.format(friendship.pk))

    def test_owner_still_sees_own_private_profile(self):
        self.client.force_login(self.other)
        self.assertContains(self.client.get(self.url), 'Alpha')

    def test_hidden_library_also_hides_favorites_wishlist_and_counters(self):
        Profile.objects.filter(user=self.other).update(profile_visibility='everyone', show_library=False)
        wishlist = Wishlist.objects.create(user=self.other)
        wishlist.games.add(self.game2)

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertNotContains(response, 'Alpha')
        self.assertNotContains(response, 'Beta')
        self.assertNotContains(response, 'Часов')

    def test_private_mode_keeps_library_choice_for_later(self):
        self.client.force_login(self.other)
        self.client.post(reverse('mfs:settings'), {'form': 'privacy', 'profile_visibility': 'private'})
        self.assertTrue(Profile.objects.get(user=self.other).show_library)


class AvatarRemoveTests(StoreTestCase):
    def test_avatar_can_be_removed_in_profile_and_in_settings(self):
        self.client.force_login(self.user)
        settings_url = reverse('mfs:settings')
        self.client.post(settings_url, {'form': 'profile', 'username': 'alice', 'avatar': make_png()})
        self.assertTrue(Profile.objects.get(user=self.user).avatar)

        # Профиль: кнопка в режиме правки, удаляется при «Сохранить»
        self.client.post(reverse('mfs:profile'), {'avatar_clear': '1'})
        self.assertFalse(Profile.objects.get(user=self.user).avatar)

        # Настройки: удаляется сразу
        self.client.post(settings_url, {'form': 'profile', 'username': 'alice', 'avatar': make_png()})
        self.client.post(settings_url, {'form': 'profile', 'username': 'alice', 'avatar_clear': '1'})
        self.assertFalse(Profile.objects.get(user=self.user).avatar)

    def test_new_avatar_wins_over_remove_flag(self):
        self.client.force_login(self.user)
        self.client.post(reverse('mfs:profile'), {'avatar_clear': '1', 'avatar': make_png()})
        self.assertTrue(Profile.objects.get(user=self.user).avatar)

    def test_each_upload_gets_new_file_name(self):
        """Новая аватарка и баннер — по новому адресу, иначе браузер покажет старые из кэша."""
        self.client.force_login(self.user)
        names = []
        for _ in range(2):
            self.client.post(reverse('mfs:profile'), {'avatar': make_png(), 'banner': make_png()})
            profile = Profile.objects.get(user=self.user)
            names.append((profile.avatar.name, profile.banner.name))
        (avatar1, banner1), (avatar2, banner2) = names
        self.assertNotEqual(avatar1, avatar2)
        self.assertNotEqual(banner1, banner2)
        self.assertTrue(avatar2.startswith('avatars/') and avatar2.endswith('.png'))
        self.assertTrue(banner2.startswith('banners/'))
        self.assertNotEqual(avatar2.rsplit('/', 1)[-1], 'a.png')  # исходное имя файла не используется


@override_settings(EMAIL_ENABLED=True, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class PasswordResetTests(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.user.email = 'alice@example.com'
        self.user.save()

    def test_reset_by_email_sets_new_password(self):
        response = self.client.post(reverse('mfs:password_reset'), {'email': 'ALICE@example.com'})
        self.assertContains(response, 'мы отправили на неё письмо')
        self.assertEqual(len(mail.outbox), 1)
        link = re.search(r'http://testserver(/password-reset/\S+/)', mail.outbox[0].body).group(1)

        self.client.post(link, {'new_password1': 'N3w-strong-pass', 'new_password2': 'N3w-strong-pass'})
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('N3w-strong-pass'))
        # Ссылка одноразовая
        self.assertContains(self.client.get(link), 'Ссылка устарела')

    def test_unknown_email_gets_same_answer_and_no_letter(self):
        response = self.client.post(reverse('mfs:password_reset'), {'email': 'nobody@example.com'})
        self.assertContains(response, 'мы отправили на неё письмо')
        self.assertEqual(len(mail.outbox), 0)

    def test_reset_requests_are_limited(self):
        for _ in range(6):
            self.client.post(reverse('mfs:password_reset'), {'email': 'alice@example.com'})
        self.assertEqual(len(mail.outbox), 5)

    @override_settings(EMAIL_ENABLED=False)
    def test_without_mail_page_offers_social_login(self):
        response = self.client.post(reverse('mfs:password_reset'), {'email': 'alice@example.com'})
        self.assertContains(response, 'Отправка писем на сайте сейчас не настроена')
        self.assertEqual(len(mail.outbox), 0)

    def test_login_page_links_to_reset(self):
        self.assertContains(self.client.get(reverse('mfs:login')), reverse('mfs:password_reset'))

    def test_reset_page_keeps_tagline_of_login_page(self):
        tagline = 'Игры, библиотека и друзья — в одном месте'
        self.assertContains(self.client.get(reverse('mfs:login')), tagline)
        self.assertContains(self.client.get(reverse('mfs:password_reset')), tagline)


class ProfileWallTests(StoreTestCase):
    def befriend(self):
        Friendship.objects.create(
            sender=self.user.profile, receiver=self.other.profile, status=Friendship.Status.ACCEPTED,
        )

    def test_friend_can_post_and_stranger_cannot(self):
        url = reverse('mfs:wall_post', args=['bob'])
        self.client.force_login(self.user)
        self.client.post(url, {'text': 'Привет!'})
        self.assertFalse(ProfileComment.objects.exists())

        self.befriend()
        response = self.client.post(url, {'text': 'Привет!'})
        self.assertRedirects(response, reverse('mfs:user_profile', args=['bob']) + '#wall', fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse('mfs:user_profile', args=['bob'])), 'Привет!')

    def test_owner_writes_on_own_wall_and_sees_it_in_profile(self):
        self.client.force_login(self.user)
        self.client.post(reverse('mfs:wall_post', args=['alice']), {'text': 'Моя запись'})
        response = self.client.get(reverse('mfs:profile'))
        self.assertContains(response, 'Моя запись')
        # Дата записи: «30 ноя. 2026г. в 19:34»
        self.assertRegex(response.content.decode(), r'\d{2} \S+ \d{4}г\. в \d{2}:\d{2}')

    def test_author_and_wall_owner_can_delete_others_cannot(self):
        self.befriend()
        comment = ProfileComment.objects.create(author=self.user, profile=self.other.profile, text='Запись')
        carol = User.objects.create_user('carol')
        self.client.force_login(carol)
        self.client.post(reverse('mfs:wall_delete', args=[comment.pk]))
        self.assertTrue(ProfileComment.objects.exists())

        self.client.force_login(self.other)  # владелец стены
        self.client.post(reverse('mfs:wall_delete', args=[comment.pk]))
        self.assertFalse(ProfileComment.objects.exists())


class SettingsAvatarRemoveTests(StoreTestCase):
    def test_settings_have_trash_button_on_avatar(self):
        self.user.profile.avatar = make_png()
        self.user.profile.save()
        self.client.force_login(self.user)
        response = self.client.get(reverse('mfs:settings'))
        self.assertContains(response, 'class="avatar-remove" id="avatarRemove"')
        self.assertNotContains(response, 'avatar-remove-link')


class SocialLinkTests(StoreTestCase):
    def test_settings_show_linked_social_account(self):
        SocialAccount.objects.create(user=self.user, provider='discord', uid='42', extra_data={'username': 'alice_d'})
        self.client.force_login(self.user)
        response = self.client.get(reverse('mfs:settings'))
        self.assertContains(response, 'Вход через соцсети')
        self.assertContains(response, 'Привязан')


class CancelFriendRequestTests(StoreTestCase):
    def test_sent_request_can_be_cancelled_from_profile_page(self):
        self.client.force_login(self.user)
        self.client.post(reverse('mfs:friend_request'), {'username': 'bob'})
        request = Friendship.objects.get(sender=self.user.profile, receiver=self.other.profile)

        response = self.client.get(reverse('mfs:user_profile', args=['bob']))
        self.assertContains(response, 'Заявка отправлена')
        self.assertContains(response, 'id="cancelRequestBtn"')
        self.assertContains(response, reverse('mfs:friend_remove', args=[request.pk]))

        self.assertEqual(self.client.post(reverse('mfs:friend_remove', args=[request.pk])).json()['status'], 'success')
        self.assertFalse(Friendship.objects.exists())
        self.assertContains(self.client.get(reverse('mfs:user_profile', args=['bob'])), 'id="addFriendBtn"')


class BlockTests(StoreTestCase):
    def setUp(self):
        super().setUp()
        Friendship.objects.create(sender=self.user.profile, receiver=self.other.profile, status=Friendship.Status.ACCEPTED)
        self.client.force_login(self.user)

    def block(self):
        return self.client.post(reverse('mfs:user_block', args=['bob']))

    def test_block_removes_friendship_nickname_and_pending_gifts(self):
        FriendNickname.objects.create(owner=self.user, friend=self.other, nickname='Бобби')
        Gift.objects.create(sender=self.other, receiver=self.user, game=self.game, delivered=False,
                            deliver_at=timezone.now() + timedelta(days=1))
        self.assertRedirects(self.block(), reverse('mfs:user_profile', args=['bob']))
        self.assertTrue(Block.objects.filter(blocker=self.user, blocked=self.other).exists())
        self.assertFalse(Friendship.objects.exists())
        self.assertFalse(FriendNickname.objects.exists())
        self.assertFalse(Gift.objects.exists())

    def test_blocked_user_sees_closed_profile_and_cannot_send_request(self):
        self.block()
        self.client.force_login(self.other)
        response = self.client.get(reverse('mfs:user_profile', args=['alice']))
        self.assertContains(response, 'Пользователь закрыл свой профиль.')
        self.assertNotContains(response, 'class="profile-actions"')
        response = self.client.post(reverse('mfs:friend_request'), {'username': 'alice'})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Friendship.objects.exists())
        # И сам заблокировавший не может отправить заявку, пока не разблокирует
        self.client.force_login(self.user)
        self.assertEqual(self.client.post(reverse('mfs:friend_request'), {'username': 'bob'}).status_code, 400)

    def test_blocker_sees_unblock_button_and_not_in_settings(self):
        self.block()
        self.assertContains(self.client.get(reverse('mfs:user_profile', args=['bob'])), 'Разблокировать')
        # Список заблокированных — только во вкладке «Друзья», в настройках его нет
        self.assertNotContains(self.client.get(reverse('mfs:settings')), reverse('mfs:user_unblock', args=['bob']))

        response = self.client.post(reverse('mfs:user_unblock', args=['bob']),
                                    {'next': reverse('mfs:profile') + '#friends'})
        self.assertRedirects(response, reverse('mfs:profile') + '#friends', fetch_redirect_response=False)
        self.assertFalse(Block.objects.exists())
        self.assertEqual(self.client.post(reverse('mfs:friend_request'), {'username': 'bob'}).status_code, 200)

    def test_other_profile_shows_friends_count(self):
        response = self.client.get(reverse('mfs:user_profile', args=['bob']))
        self.assertContains(response, '<span>Друзей</span>')
        self.assertEqual(len(response.context['friends']), 1)
        self.assertContains(response, '<span>(1)</span>')

    def test_blocked_profile_marked_and_activity_hidden(self):
        UserLibrary.objects.create(user=self.other, game=self.game, last_played=timezone.now(), playtime_seconds=3600)
        response = self.client.get(reverse('mfs:user_profile', args=['bob']))
        self.assertNotContains(response, 'class="ban-overlay"')
        self.assertContains(response, self.game.title)

        self.block()
        response = self.client.get(reverse('mfs:user_profile', args=['bob']))
        self.assertContains(response, ' is-blocked"')
        self.assertContains(response, 'class="ban-overlay"')
        self.assertContains(response, 'Активность скрыта')
        self.assertNotContains(response, self.game.title)
        self.assertEqual(response.context['recent_games'], [])

    def test_blocked_list_in_friends_tab(self):
        self.block()
        response = self.client.get(reverse('mfs:profile'))
        self.assertContains(response, 'id="blocked"')
        self.assertContains(response, reverse('mfs:user_unblock', args=['bob']))
        self.assertContains(response, 'class="ban-overlay"')  # знак запрета на аватарке в списке

    def test_hidden_friend_profile_still_has_friend_menu(self):
        Profile.objects.filter(user=self.other).update(profile_visibility=Profile.Visibility.PRIVATE)
        response = self.client.get(reverse('mfs:user_profile', args=['bob']))
        self.assertContains(response, 'Профиль скрыт')
        self.assertContains(response, 'id="friendMenuBtn"')
        self.assertContains(response, 'id="nicknameOpen"')
        self.assertContains(response, 'class="page-back" data-back')

    def test_friend_search_marks_blocked(self):
        self.block()
        data = self.client.get(reverse('mfs:friends_search'), {'q': 'bob'}).json()
        self.assertEqual(data['users'][0]['state'], 'blocked')
        self.client.force_login(self.other)
        data = self.client.get(reverse('mfs:friends_search'), {'q': 'ali'}).json()
        self.assertEqual(data['users'][0]['state'], 'closed')

    def test_block_needs_post_and_not_self(self):
        self.assertEqual(self.client.get(reverse('mfs:user_block', args=['bob'])).status_code, 405)
        self.client.post(reverse('mfs:user_block', args=['alice']))
        self.assertFalse(Block.objects.exists())


class FriendNicknameTests(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.friendship = Friendship.objects.create(
            sender=self.user.profile, receiver=self.other.profile, status=Friendship.Status.ACCEPTED,
        )
        self.client.force_login(self.user)
        self.url = reverse('mfs:friend_nickname', args=['bob'])

    def test_nickname_shown_with_real_name_only_to_owner(self):
        self.client.post(self.url, {'nickname': '  Бобби  '})
        self.assertEqual(FriendNickname.objects.get().nickname, 'Бобби')
        expected = 'Бобби <span class="nick-original">(bob)</span>'
        self.assertContains(self.client.get(reverse('mfs:user_profile', args=['bob'])), expected)
        self.assertContains(self.client.get(reverse('mfs:profile')), expected)
        self.assertContains(self.client.get(reverse('mfs:game_detail', args=[self.game.pk])), expected)
        self.assertEqual(self.client.get(reverse('mfs:friends_search'), {'q': 'bob'}).json()['users'][0]['nickname'], 'Бобби')

        # Сам bob и другие свой ник не видят
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse('mfs:user_profile', args=['bob'])), 'Бобби')

    def test_empty_nickname_resets_and_only_friends_allowed(self):
        self.client.post(self.url, {'nickname': 'Бобби'})
        self.client.post(self.url, {'nickname': ''})
        self.assertFalse(FriendNickname.objects.exists())

        User.objects.create_user('carol', password='Str0ng-pass-123')
        self.client.post(reverse('mfs:friend_nickname', args=['carol']), {'nickname': 'Кэрол'})
        self.assertFalse(FriendNickname.objects.exists())

    def test_unfriend_forgets_nickname(self):
        self.client.post(self.url, {'nickname': 'Бобби'})
        self.client.post(reverse('mfs:friend_remove', args=[self.friendship.pk]))
        self.assertFalse(FriendNickname.objects.exists())
