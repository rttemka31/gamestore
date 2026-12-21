"""Админка игр: черновики, действия над списком, загрузка скриншотов пачкой и импорт из Steam."""
import io
import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest import mock

from PIL import Image
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from .. import steam_import
from ..models import Collection, Game, Genre, Screenshot, UserLibrary, expire_discounts
from .base import StoreTestCase


def png_bytes():
    buffer = io.BytesIO()
    Image.new('RGB', (4, 2), 'red').save(buffer, 'PNG')
    return buffer.getvalue()


def ico_bytes():
    """Иконка .ico с двумя размерами, как clienticon в Steam."""
    buffer = io.BytesIO()
    Image.new('RGBA', (64, 64), 'red').save(buffer, 'ICO', sizes=[(16, 16), (64, 64)])
    return buffer.getvalue()


class DraftGameTests(StoreTestCase):
    """Черновик не виден на сайте и не продаётся, но администратор может открыть его страницу."""
    def setUp(self):
        super().setUp()
        self.draft = Game.objects.create(author=self.other, title='Draft Game', price=Decimal('50'), is_published=False)
        self.admin = User.objects.create_superuser('admin', password='Str0ng-pass-123')

    def test_hidden_from_store(self):
        self.assertNotIn(self.draft, Game.objects.all())
        self.assertIn(self.draft, Game.all_objects.all())
        for url in (reverse('mfs:index'), reverse('mfs:catalog'), reverse('mfs:game_search_ajax') + '?q=Draft'):
            self.assertNotContains(self.client.get(url), 'Draft Game')

    def test_page_only_for_staff(self):
        url = reverse('mfs:game_detail', args=[self.draft.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.admin)
        response = self.client.get(url)
        self.assertContains(response, 'Draft Game')
        self.assertContains(response, 'badge-draft')

    def test_cannot_buy_or_wishlist(self):
        self.client.force_login(self.user)
        self.assertEqual(self.ajax_add(self.draft).status_code, 404)
        self.assertEqual(self.client.post(reverse('mfs:wishlist_toggle', args=[self.draft.pk])).status_code, 404)

    def test_bought_game_stays_in_library(self):
        self.user.purchased_games.add(self.game)
        UserLibrary.objects.create(user=self.user, game=self.game)
        Game.objects.filter(pk=self.game.pk).update(is_published=False)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse('mfs:library')), 'Alpha')

    def test_expired_discount_removed_from_draft(self):
        Game.all_objects.filter(pk=self.draft.pk).update(discount=30, discount_until=timezone.now() - timedelta(minutes=1))
        expire_discounts()
        self.draft.refresh_from_db()
        self.assertEqual((self.draft.discount, self.draft.discount_until), (0, None))


class GameAdminTests(StoreTestCase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_superuser('admin', password='Str0ng-pass-123')
        self.client.force_login(self.admin)
        self.changelist = reverse('admin:mfs_game_changelist')

    def run_action(self, action, games, **extra):
        data = {'action': action, '_selected_action': [game.pk for game in games], **extra}
        return self.client.post(self.changelist, data)

    def test_changelist_with_filters(self):
        for query in ('', '?is_published__exact=0', '?sale=yes', '?sale=timed', '?sale=no', '?sale=free', '?q=Alpha'):
            self.assertEqual(self.client.get(self.changelist + query).status_code, 200, query)
        response = self.client.get(self.changelist + '?sale=yes')
        self.assertContains(response, 'Alpha')
        self.assertNotContains(response, '>Beta<')

    def test_index_quick_links(self):
        response = self.client.get(reverse('admin:index'))
        self.assertContains(response, reverse('admin:mfs_game_steam_import'))
        self.assertContains(response, self.changelist + '?is_published__exact=0')

    def test_set_discount_shows_form_then_applies(self):
        response = self.run_action('set_discount', [self.game, self.game2])
        self.assertContains(response, 'Последний день скидки')
        self.assertContains(response, 'Beta')

        last_day = timezone.localdate() + timedelta(days=3)
        response = self.run_action('set_discount', [self.game, self.game2], apply='1', discount='30', last_day=last_day.isoformat())
        self.assertRedirects(response, self.changelist, fetch_redirect_response=False)
        until = timezone.make_aware(datetime.combine(last_day + timedelta(days=1), time.min))
        for game in (self.game, self.game2):
            game.refresh_from_db()
            self.assertEqual((game.discount, game.discount_until), (30, until))

    def test_set_discount_rejects_past_day(self):
        response = self.run_action('set_discount', [self.game2], apply='1', discount='30',
                                   last_day=(timezone.localdate() - timedelta(days=1)).isoformat())
        self.assertContains(response, 'Этот день уже прошёл')
        self.game2.refresh_from_db()
        self.assertEqual(self.game2.discount, 0)

    def test_remove_discount(self):
        self.run_action('remove_discount', [self.game])
        self.game.refresh_from_db()
        self.assertEqual(self.game.discount, 0)

    def test_add_to_collection(self):
        collection = Collection.objects.create(title='Хиты', slug='hits')
        self.run_action('add_to_collection', [self.game, self.game2], apply='1', collection=str(collection.pk))
        self.assertEqual(set(collection.game_products.all()), {self.game, self.game2})

    def test_publish_and_unpublish(self):
        self.run_action('unpublish', [self.game])
        self.assertFalse(Game.all_objects.get(pk=self.game.pk).is_published)
        self.run_action('publish', [self.game])
        self.assertTrue(Game.all_objects.get(pk=self.game.pk).is_published)

    def test_drafts_listed_in_admin(self):
        Game.objects.filter(pk=self.game2.pk).update(is_published=False)
        self.assertContains(self.client.get(self.changelist + '?is_published__exact=0'), 'Beta')

    def change_game2(self, **fields):
        """Отправляет форму изменения игры Beta, как кнопка «Сохранить» в админке."""
        data = {
            'title': 'Beta', 'author': self.other.pk, 'age_rating': '', 'description': '', 'long_description': '',
            'trailer_sensitive': '', 'price': '300', 'discount': '0', 'discount_until_0': '', 'discount_until_1': '',
            'is_published': 'on', 'release_date': '2024-01-01', 'size_gb': '',
            'screenshots-TOTAL_FORMS': '0', 'screenshots-INITIAL_FORMS': '0',
            'screenshots-MIN_NUM_FORMS': '0', 'screenshots-MAX_NUM_FORMS': '1000',
            '_save': 'Сохранить', **fields,
        }
        return self.client.post(reverse('admin:mfs_game_change', args=[self.game2.pk]), data)

    def test_bulk_screenshot_upload(self):
        response = self.change_game2(screenshots_upload=[
            SimpleUploadedFile('one.png', png_bytes(), content_type='image/png'),
            SimpleUploadedFile('two.png', png_bytes(), content_type='image/png'),
        ])
        self.assertRedirects(response, self.changelist, fetch_redirect_response=False)
        self.assertEqual(Screenshot.objects.filter(game=self.game2).count(), 2)

    def test_bulk_upload_rejects_not_images(self):
        response = self.change_game2(screenshots_upload=[SimpleUploadedFile('a.txt', b'text', content_type='text/plain')])
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Screenshot.objects.filter(game=self.game2).exists())

    def test_discount_over_100_rejected(self):
        self.assertEqual(self.change_game2(discount='150').status_code, 200)
        self.game2.refresh_from_db()
        self.assertEqual(self.game2.discount, 0)
        self.assertEqual(self.change_game2(discount='20').status_code, 302)


STEAM_APP = {
    'type': 'game',
    'name': 'Space Game',
    'required_age': '16',
    'is_free': False,
    'short_description': 'Короткое <b>описание</b> &amp; всё',
    'about_the_game': 'Первый абзац.<h2 class="bb_tag">ЗАГОЛОВОК</h2>Текст<br>строка',
    'release_date': {'coming_soon': False, 'date': '3 мар. 2020 г.'},
    'price_overview': {'currency': 'UAH', 'initial': 22500, 'final': 11250, 'discount_percent': 50},
    'genres': [{'id': '1', 'description': 'Экшены'}, {'id': '23', 'description': 'Инди'}],
    'categories': [{'id': 2, 'description': 'Для одного игрока'}, {'id': 22, 'description': 'Достижения Steam'}],
    'content_descriptors': {'ids': [2, 5]},
    'pc_requirements': {'minimum': '<strong>Место на диске:</strong> 512 MB'},
    'header_image': 'https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/42/header.jpg?t=1',
    'screenshots': [
        {'path_full': 'https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/42/ss_1.jpg'},
        {'path_full': 'https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/42/ss_2.jpg'},
    ],
}


CLIENT_ICON = 'c' * 40
STEAM_ASSETS = {
    'asset_url_format': 'steam/apps/42/${FILENAME}?t=1',
    'library_hero': 'abc/library_hero_russian.jpg',
    'library_hero_2x': 'abc/library_hero_russian_2x.jpg',
    'community_icon': 'd' * 40,
}


def fake_steam(app=STEAM_APP, success=True, missing=()):
    """Подмена скачивания: ответы API и картинки. missing — части адресов, которых в Steam «нет» (404)."""
    def download(url, limit):
        if any(part in url for part in missing):
            raise OSError('HTTP Error 404')
        if 'appdetails' in url:
            return json.dumps({'42': {'success': success, 'data': app}}).encode()
        if 'IStoreBrowseService' in url:
            return json.dumps({'response': {'store_items': [{'appid': 42, 'assets': STEAM_ASSETS}]}}).encode()
        if 'steamcmd.net' in url:
            return json.dumps({'data': {'42': {'common': {'clienticon': CLIENT_ICON}}}}).encode()
        if url.endswith('.ico'):
            return ico_bytes()
        return png_bytes()
    return mock.patch.object(steam_import, '_download', side_effect=download)


def downloaded(fake):
    """Адреса, которые импорт пытался скачать."""
    return [call.args[0] for call in fake.call_args_list]


class SteamParsingTests(StoreTestCase):
    def test_app_id(self):
        self.assertEqual(steam_import.parse_app_id('https://store.steampowered.com/app/105600/Terraria/'), 105600)
        self.assertEqual(steam_import.parse_app_id(' 570 '), 570)
        with self.assertRaises(steam_import.SteamImportError):
            steam_import.parse_app_id('https://example.com/game')

    def test_release_date(self):
        self.assertEqual(steam_import.parse_release_date('16 мая. 2011 г.'), date(2011, 5, 16))
        self.assertEqual(steam_import.parse_release_date('3 мар. 2020 г.'), date(2020, 3, 3))
        self.assertEqual(steam_import.parse_release_date('1 дек. 2023 г.'), date(2023, 12, 1))
        self.assertIsNone(steam_import.parse_release_date('Скоро'))

    def test_age_rating(self):
        self.assertEqual(steam_import.age_rating({'required_age': 18}), '18+')
        self.assertEqual(steam_import.age_rating({'required_age': 0, 'ratings': {'pegi': {'rating': '12'}}}), '12+')
        self.assertEqual(steam_import.age_rating({'required_age': 0}), '')

    def test_only_steam_hosts(self):
        with self.assertRaises(steam_import.SteamImportError):
            steam_import._download('https://evil.example.com/steamstatic.com/a.jpg', 100)
        with self.assertRaises(steam_import.SteamImportError):
            steam_import._download('http://store.steampowered.com/api/appdetails', 100)


class SteamImportTests(StoreTestCase):
    def setUp(self):
        super().setUp()
        for name, slug in (('Экшен', 'action'), ('Для одного игрока', 'single'), ('Насилие', 'violence')):
            Genre.objects.create(name=name, slug=slug)
        self.admin = User.objects.create_superuser('admin', password='Str0ng-pass-123')

    def test_creates_draft_with_media(self):
        with fake_steam():
            game, notes = steam_import.import_game(42, self.admin)
        game = Game.all_objects.get(pk=game.pk)
        self.assertFalse(game.is_published)
        self.assertEqual(game.title, 'Space Game')
        self.assertEqual(game.description, 'Короткое описание & всё')
        self.assertEqual(game.long_description, 'Первый абзац.\n\nЗАГОЛОВОК\n\nТекст\nстрока')
        self.assertEqual((game.price, game.discount), (Decimal('225.00'), 50))
        self.assertEqual(game.age_rating, '16+')
        self.assertEqual(game.release_date, date(2020, 3, 3))
        self.assertEqual(game.size_gb, Decimal('0.5'))
        self.assertEqual(game.author, self.admin)
        self.assertEqual({g.name for g in game.genres.all()}, {'Экшен', 'Для одного игрока', 'Насилие'})
        self.assertTrue(game.cover.name.startswith('covers/steam_42_header'))
        self.assertEqual(game.screenshots.count(), 2)

        text = ' '.join(notes)
        self.assertIn('скидка 50%', text)
        self.assertIn('Инди', text)
        self.assertNotIn('Достижения', text)
        self.assertNotIn('Не удалось', text)

    def test_library_hero_and_client_icon(self):
        with fake_steam() as fake:
            game, notes = steam_import.import_game(42, self.admin)
        urls = downloaded(fake)
        # Шапка — library_hero по адресу из списка картинок (с хешем), 2x не понадобилась
        self.assertIn('https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/42/abc/library_hero_russian.jpg?t=1', urls)
        self.assertFalse(any('library_hero_russian_2x' in url for url in urls))
        self.assertTrue(game.cover_hd.name.startswith('covers_hd/steam_42_hero'))
        # Иконка — clienticon: из .ico взят самый крупный размер и сохранён в PNG
        self.assertIn(f'https://cdn.cloudflare.steamstatic.com/steamcommunity/public/images/apps/42/{CLIENT_ICON}.ico', urls)
        self.assertTrue(game.icon.name.startswith('icons/steam_42_icon') and game.icon.name.endswith('.png'))
        with Image.open(game.icon) as icon:
            self.assertEqual(icon.size, (64, 64))

    def test_hero_2x_and_community_icon_as_fallback(self):
        with fake_steam(missing=('library_hero_russian.jpg', '.ico')) as fake:
            game, notes = steam_import.import_game(42, self.admin)
        urls = downloaded(fake)
        self.assertTrue(any('library_hero_russian_2x.jpg' in url for url in urls))
        self.assertTrue(game.cover_hd)
        self.assertIn(f'https://cdn.cloudflare.steamstatic.com/steamcommunity/public/images/apps/42/{"d" * 40}.jpg', urls)
        self.assertTrue(game.icon)
        self.assertNotIn('Не удалось', ' '.join(notes))

    def test_missing_pictures_are_noted(self):
        with fake_steam(missing=('library_hero', 'images/apps', 'steamcmd.net', 'IStoreBrowseService')):
            game, notes = steam_import.import_game(42, self.admin)
        self.assertFalse(game.cover_hd)
        self.assertFalse(game.icon)
        text = ' '.join(notes)
        self.assertIn('HD обложку', text)
        self.assertIn('иконку', text)

    def test_screenshots_are_limited(self):
        shots = [{'path_full': f'https://shared.akamai.steamstatic.com/ss_{n}.jpg'} for n in range(12)]
        with fake_steam(app={**STEAM_APP, 'screenshots': shots}):
            game, notes = steam_import.import_game(42, self.admin)
        self.assertEqual(game.screenshots.count(), steam_import.MAX_SCREENSHOTS)

    def test_duplicate_title(self):
        Game.objects.create(title='space game', price=Decimal('1'))
        with fake_steam(), self.assertRaisesMessage(steam_import.SteamImportError, 'уже есть'):
            steam_import.import_game(42, self.admin)

    def test_not_found_and_not_a_game(self):
        with fake_steam(success=False), self.assertRaises(steam_import.SteamImportError):
            steam_import.import_game(42, self.admin)
        with fake_steam(app={**STEAM_APP, 'type': 'dlc'}), self.assertRaisesMessage(steam_import.SteamImportError, 'не игра'):
            steam_import.import_game(42, self.admin)
        self.assertFalse(Game.all_objects.filter(title='Space Game').exists())

    def test_free_game(self):
        app = {**STEAM_APP, 'is_free': True, 'price_overview': None}
        with fake_steam(app=app):
            game, notes = steam_import.import_game(42, self.admin)
        self.assertEqual((game.price, game.discount), (Decimal('0'), 0))
        self.assertNotIn('цену', ' '.join(notes))

    def test_admin_page(self):
        url = reverse('admin:mfs_game_steam_import')
        self.client.force_login(self.user)
        self.assertNotEqual(self.client.get(url).status_code, 200)  # не администратор

        self.client.force_login(self.admin)
        self.assertContains(self.client.get(url), 'Ссылка на игру в Steam')
        self.assertContains(self.client.post(url, {'link': 'не ссылка'}), 'Нужна ссылка')

        with fake_steam():
            response = self.client.post(url, {'link': 'https://store.steampowered.com/app/42/Space_Game/'}, follow=True)
        game = Game.all_objects.get(title='Space Game')
        self.assertRedirects(response, reverse('admin:mfs_game_change', args=[game.pk]))
        self.assertContains(response, 'добавлена из Steam черновиком')
        self.assertContains(response, 'скидка 50%')
