from datetime import datetime, time, timedelta

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe

from . import gift_hunt as hunt_rules
from . import steam_import
from .models import Collection, Dlc, Game, Genre, Gift, GiftHunt, News, Review, Screenshot, UserLibrary
from .templatetags.store_extras import playtime
from .thumbnails import thumbnail_url

def _preview(file, field, style, empty='—'):
    """Превью картинки в админке. <img data-preview-for> есть всегда (без файла — скрытый):
    admin-preview.js подставляет в него выбранный файл сразу, ещё до сохранения."""
    if file:
        return format_html('<img src="{}" data-preview-for="{}" style="{}" alt="">', file.url, field, style)
    return format_html('<img data-preview-for="{}" style="{}" alt="" hidden><span data-preview-empty>{}</span>',
                       field, style, empty)


# Где на сайте видны обложки: подпись, размер кадра (ширина, высота), точка кадрирования, подпись размера.
# Картинка заполняет кадр и обрезается по краям, как на сайте (object-fit: cover)
HD_COVER_FRAMES = (
    ('Игра недели — компьютер', 755, 375, 'center', '755×375'),
    ('Игра недели — телефон', 345, 220, 'center', '345×220'),
    ('Шапка библиотеки — экран 1440px', 1190, 400, 'center 30%', '1190×400'),
    ('Шапка библиотеки — экран 1920px', 1670, 400, 'center 30%', '1670×400'),
    ('Шапка библиотеки — телефон', 375, 240, 'center 30%', '375×240'),
    ('Обложка трейлера', 16, 9, 'center', '16:9'),
)
COVER_FRAMES = (
    ('Карточка в магазине и каталоге', 389, 150, 'center', '389×150'),
    ('Галерея на странице игры', 16, 9, 'center', '16:9'),
    ('Корзина, избранное, активность', 2, 1, 'center', '2:1'),
)
FRAME_HEIGHT = 110  # высота кадров в админке: так помещаются в строку и видна разница пропорций


def _cover_frames(kind, frames, url):
    """Ряд кадров с одной картинкой в пропорциях разных мест сайта."""
    hidden = mark_safe('' if url else ' hidden')
    return format_html_join('', (
        '<figure style="margin: 0; max-width: 100%;">'
        '<div style="width: {}px; max-width: 100%; aspect-ratio: {} / {}; overflow: hidden; border-radius: 8px; '
        'background: var(--darkened-bg); border: 1px solid var(--hairline-color);">'
        '<img data-frame="{}" src="{}" alt="" style="width: 100%; height: 100%; object-fit: cover; object-position: {}; display: block;"{}>'
        '</div><figcaption style="margin-top: 4px; font-size: 12px; color: var(--body-quiet-color);">{} · {}</figcaption></figure>'
    ), ((round(FRAME_HEIGHT * w / h), w, h, kind, url, position, hidden, label, size)
        for label, w, h, position, size in frames))


@admin.register(Genre)
class GenreAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug')
    prepopulated_fields = {'slug': ('name',)}

@admin.register(Collection)
class CollectionAdmin(admin.ModelAdmin):
    list_display = ('title', 'slug')
    prepopulated_fields = {'slug': ('title',)}

class ScreenshotInline(admin.TabularInline):
    model = Screenshot
    extra = 1
    fields = ('image', 'image_preview', 'sensitive')
    readonly_fields = ('image_preview',)

    def image_preview(self, obj):
        return _preview(obj.image if obj else None, 'image',
                        'max-height: 80px; max-width: 150px; border-radius: 5px; object-fit: cover;', 'Нет изображения')
    image_preview.short_description = "Превью"

    class Media:
        js = ('js/admin-preview.js',)


class MultipleImageInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    """Поле для нескольких картинок сразу: каждая проверяется как обычная картинка."""
    def __init__(self, *args, **kwargs):
        kwargs.setdefault('widget', MultipleImageInput(attrs={'accept': 'image/*'}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        files = data if isinstance(data, (list, tuple)) else [data]
        return [image for image in (super(MultipleImageField, self).clean(file, initial) for file in files) if image]


class GameAdminForm(forms.ModelForm):
    screenshots_upload = MultipleImageField(
        required=False, label='Добавить скриншоты',
        help_text='Можно выбрать сразу несколько файлов — после сохранения они появятся в списке скриншотов внизу.',
    )

    class Meta:
        model = Game
        fields = '__all__'


class DiscountActionForm(forms.Form):
    discount = forms.IntegerField(label='Скидка, %', min_value=1, max_value=100)
    last_day = forms.DateField(
        label='Последний день скидки', required=False, widget=forms.DateInput(attrs={'type': 'date'}),
        help_text='Скидка снимется сама в 0:00 следующего дня. Пусто — скидка без срока.',
    )

    def clean_last_day(self):
        last_day = self.cleaned_data['last_day']
        if last_day and last_day < timezone.localdate():
            raise forms.ValidationError('Этот день уже прошёл.')
        return last_day


class CollectionActionForm(forms.Form):
    collection = forms.ModelChoiceField(Collection.objects.order_by('title'), label='Подборка')


class SteamImportForm(forms.Form):
    link = forms.CharField(
        label='Ссылка на игру в Steam или её номер', max_length=300,
        widget=forms.TextInput(attrs={'placeholder': 'https://store.steampowered.com/app/105600/Terraria/', 'size': 60, 'autofocus': True}),
    )

    def clean_link(self):
        try:
            return steam_import.parse_app_id(self.cleaned_data['link'])
        except steam_import.SteamImportError as error:
            raise forms.ValidationError(str(error)) from error


class DiscountFilter(admin.SimpleListFilter):
    title = 'скидка'
    parameter_name = 'sale'

    def lookups(self, request, model_admin):
        return [('yes', 'Со скидкой'), ('timed', 'Скидка со сроком'), ('no', 'Без скидки'), ('free', 'Бесплатные')]

    def queryset(self, request, queryset):
        return {
            'yes': lambda: queryset.filter(discount__gt=0),
            'timed': lambda: queryset.filter(discount__gt=0, discount_until__isnull=False),
            'no': lambda: queryset.filter(discount=0, price__gt=0),
            'free': lambda: queryset.filter(Q(price=0) | Q(discount__gte=100)),
        }.get(self.value(), lambda: queryset)()


@admin.register(Game)
class GameAdmin(admin.ModelAdmin):
    form = GameAdminForm
    list_display = ('cover_thumb', 'title', 'price', 'discount', 'discount_until_short',
                    'is_published', 'is_not_on_steam', 'is_game_of_the_week')
    # Нажатие на обложку или название открывает игру — там обложку можно заменить
    list_display_links = ('cover_thumb', 'title')
    # Цену, скидку и отметки можно менять прямо в списке и сохранить все строки одной кнопкой
    list_editable = ('price', 'discount', 'is_published', 'is_not_on_steam', 'is_game_of_the_week')
    list_filter = ('is_published', DiscountFilter, 'genres', 'collections', 'is_not_on_steam')
    search_fields = ('title', 'description')
    actions = ('set_discount', 'remove_discount', 'add_to_collection', 'publish', 'unpublish')
    filter_horizontal = ('genres', 'collections')
    inlines = [ScreenshotInline]

    readonly_fields = ('icon_preview', 'cover_preview', 'cover_hd_preview', 'cover_site_preview')

    fieldsets = (
        ('Основная информация', {
            'fields': (
                'title',
                'author',
                'age_rating',
                'description',
                'long_description',
            )
        }),
        ('Медиафайлы', {
            'fields': (
                ('icon', 'icon_preview'),
                ('cover', 'cover_preview'),
                ('cover_hd', 'cover_hd_preview'),
                'cover_site_preview',
                ('trailer_file', 'trailer_sensitive'),
                'screenshots_upload',
            ),
        }),
        ('Продажи и статус', {
            'fields': (
                ('price', 'discount', 'discount_until'),
                ('is_published', 'is_not_on_steam', 'is_game_of_the_week'),
                'release_date',
                'size_gb',
            ),
        }),
        ('Категории', {
            'fields': ('genres', 'collections'),
        }),
    )

    def get_changeform_initial_data(self, request):
        # Автор новой игры по умолчанию — тот, кто её добавляет
        return {'author': request.user.pk, **super().get_changeform_initial_data(request)}

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        for image in form.cleaned_data.get('screenshots_upload') or []:
            Screenshot.objects.create(game=form.instance, image=image)

    # Импорт из Steam — своя страница внутри раздела игр: /admin/mfs/game/steam-import/
    def get_urls(self):
        return [
            path('steam-import/', self.admin_site.admin_view(self.steam_import_view), name='mfs_game_steam_import'),
            *super().get_urls(),
        ]

    def steam_import_view(self, request):
        if not self.has_add_permission(request):
            raise PermissionDenied
        form = SteamImportForm(request.POST or None)
        if request.method == 'POST' and form.is_valid():
            try:
                game, notes = steam_import.import_game(form.cleaned_data['link'], request.user)
            except steam_import.SteamImportError as error:
                form.add_error('link', str(error))
            else:
                self.log_addition(request, game, [{'added': {}}])
                self.message_user(request, f'«{game.title}» добавлена из Steam черновиком: проверьте поля '
                                           f'и поставьте галочку «Опубликована».', messages.SUCCESS)
                for note in notes:
                    self.message_user(request, note, messages.WARNING)
                return redirect('admin:mfs_game_change', game.pk)
        return TemplateResponse(request, 'admin/mfs/game/steam_import.html', {
            **self.admin_site.each_context(request),
            'title': 'Импорт игры из Steam',
            'opts': self.model._meta,
            'form': form,
        })

    # Действия над выбранными играми в списке
    def _action_form_page(self, request, queryset, form, title, action, submit_label):
        """Промежуточная страница действия: форма с параметрами, выбранные игры передаются скрытыми полями."""
        return TemplateResponse(request, 'admin/mfs/game/action_form.html', {
            **self.admin_site.each_context(request),
            'title': title,
            'opts': self.model._meta,
            'form': form,
            'games': queryset.order_by('title'),
            'action': action,
            'submit_label': submit_label,
            'action_checkbox_name': admin.helpers.ACTION_CHECKBOX_NAME,
        })

    @admin.action(description='Скидка на выбранные игры…', permissions=['change'])
    def set_discount(self, request, queryset):
        form = DiscountActionForm(request.POST if 'apply' in request.POST else None)
        if not form.is_valid():
            return self._action_form_page(request, queryset, form, 'Скидка на выбранные игры', 'set_discount', 'Поставить скидку')
        last_day = form.cleaned_data['last_day']
        until = timezone.make_aware(datetime.combine(last_day + timedelta(days=1), time.min)) if last_day else None
        count = queryset.update(discount=form.cleaned_data['discount'], discount_until=until)
        self.message_user(request, f'Скидка {form.cleaned_data["discount"]}% поставлена на игры: {count}.', messages.SUCCESS)
        return None

    @admin.action(description='Снять скидку', permissions=['change'])
    def remove_discount(self, request, queryset):
        count = queryset.update(discount=0, discount_until=None)
        self.message_user(request, f'Скидка снята с игр: {count}.', messages.SUCCESS)

    @admin.action(description='Добавить в подборку…', permissions=['change'])
    def add_to_collection(self, request, queryset):
        form = CollectionActionForm(request.POST if 'apply' in request.POST else None)
        if not form.is_valid():
            return self._action_form_page(request, queryset, form, 'Добавить в подборку', 'add_to_collection', 'Добавить')
        collection = form.cleaned_data['collection']
        collection.game_products.add(*queryset)
        self.message_user(request, f'В подборку «{collection}» добавлены игры: {queryset.count()}.', messages.SUCCESS)
        return None

    @admin.action(description='Опубликовать', permissions=['change'])
    def publish(self, request, queryset):
        count = queryset.update(is_published=True)
        self.message_user(request, f'Опубликовано игр: {count}.', messages.SUCCESS)

    @admin.action(description='Вернуть в черновики', permissions=['change'])
    def unpublish(self, request, queryset):
        count = queryset.update(is_published=False)
        self.message_user(request, f'В черновики убрано игр: {count}.', messages.SUCCESS)

    # Превью картинок
    def icon_preview(self, obj):
        return _preview(obj.icon if obj else None, 'icon', 'max-height: 50px; border-radius: 5px;')
    icon_preview.short_description = "Превью иконки"

    def cover_preview(self, obj):
        return _preview(obj.cover if obj else None, 'cover', 'max-height: 80px; border-radius: 15px;')
    cover_preview.short_description = "Превью обложки"

    def cover_hd_preview(self, obj):
        return _preview(obj.cover_hd if obj else None, 'cover_hd', 'max-height: 80px; border-radius: 15px;')
    cover_hd_preview.short_description = "Превью HD обложки"

    @admin.display(description='Обложки на сайте')
    def cover_site_preview(self, obj):
        # Видно, что останется от картинки в каждом месте сайта; admin-preview.js
        # подставляет сюда выбранный файл сразу, ещё до сохранения
        cover = obj.cover.url if obj and obj.cover else ''
        cover_hd = obj.cover_hd.url if obj and obj.cover_hd else ''
        row = 'display: flex; flex-wrap: wrap; gap: 12px; margin-top: 6px;'
        return format_html(
            '<div data-cover-frames data-cover="{}" data-cover-hd="{}" style="display: flex; flex-direction: column; gap: 16px;">'
            '<div><strong>HD обложка</strong> <span class="help">— если её нет, сайт берёт обычную</span>'
            '<div style="{}">{}</div></div>'
            '<div><strong>Обычная обложка</strong><div style="{}">{}</div></div>'
            '</div>',
            cover, cover_hd,
            row, _cover_frames('hd', HD_COVER_FRAMES, cover_hd or cover),
            row, _cover_frames('cover', COVER_FRAMES, cover),
        )

    @admin.display(description='Скидка до', ordering='discount_until')
    def discount_until_short(self, obj):
        # Коротко, чтобы столбцы списка помещались рядом с фильтром
        return date_format(timezone.localtime(obj.discount_until), 'd.m.Y H:i') if obj.discount_until else '—'

    @admin.display(description='Обложка')
    def cover_thumb(self, obj):
        # В списке игр — маленькая обложка (HD, если есть), чтобы игру было видно сразу
        field = obj.cover_hd or obj.cover
        if not field:
            return '—'
        return format_html('<img src="{}" alt="" style="width: 96px; height: 48px; object-fit: cover; border-radius: 6px; display: block;">',
                           thumbnail_url(field, '192x96'))

    class Media:
        # admin-cover-crop.js — окно кропа обложки при выборе файла
        js = ('js/admin-preview.js', 'js/admin-cover-crop.js')

@admin.register(Dlc)
class DlcAdmin(admin.ModelAdmin):
    list_display = ('title', 'price', 'discount', 'discount_until')

@admin.register(News)
class NewsAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "is_published", "is_pinned", "created_at")
    list_editable = ("is_published", "is_pinned")
    list_filter = ("is_published", "is_pinned", "category")
    search_fields = ("title", "description")
    date_hierarchy = "created_at"
    actions = ("publish", "unpublish")
    filter_horizontal = ("games",)
    fieldsets = (
        (None, {"fields": ("title", "category", "description", "image", "games")}),
        ("Публикация", {"fields": ("is_published", "is_pinned")}),
    )

    @admin.action(description="Опубликовать выбранные новости")
    def publish(self, request, queryset):
        queryset.update(is_published=True)

    @admin.action(description="Снять с публикации (в черновики)")
    def unpublish(self, request, queryset):
        queryset.update(is_published=False)


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ('game', 'user', 'rating', 'created_at')
    list_filter = ('rating',)
    search_fields = ('game__title', 'user__username', 'text')
    list_select_related = ('game', 'user')


@admin.register(Gift)
class GiftAdmin(admin.ModelAdmin):
    list_display = ('game', 'sender', 'receiver', 'created_at', 'deliver_at', 'delivered', 'seen')
    list_filter = ('delivered', 'seen')
    search_fields = ('game__title', 'sender__username', 'receiver__username')
    list_select_related = ('game', 'sender', 'receiver')
    readonly_fields = ('created_at',)


@admin.register(UserLibrary)
class UserLibraryAdmin(admin.ModelAdmin):
    list_display = ('user', 'game', 'playtime_display', 'last_played', 'session_started_at', 'purchased_at')
    list_filter = (('session_started_at', admin.EmptyFieldListFilter),)
    search_fields = ('game__title', 'user__username')
    list_select_related = ('game', 'user')
    readonly_fields = ('purchased_at',)

    @admin.display(description='Время в игре', ordering='playtime_seconds')
    def playtime_display(self, obj):
        return playtime(obj.playtime_seconds)


class GiftHuntProgressFilter(admin.SimpleListFilter):
    title = 'прогресс'
    parameter_name = 'progress'

    def lookups(self, request, model_admin):
        return [(str(need), f'{need}+ подарков') for need, *_ in hunt_rules.REWARDS]

    def queryset(self, request, queryset):
        if self.value() and self.value().isdigit():
            return queryset.filter(found_count__gte=int(self.value()))
        return queryset


@admin.register(GiftHunt)
class GiftHuntAdmin(admin.ModelAdmin):
    """Новогодний ивент: кто участвует и сколько нашёл. Над списком — общая сводка."""
    list_display = ('user', 'found_count', 'started_at', 'last_found_at', 'coupon_used_at')
    list_filter = (GiftHuntProgressFilter,)
    search_fields = ('user__username',)
    list_select_related = ('user',)
    readonly_fields = (
        'user', 'spots', 'found', 'found_count', 'opened', 'started_at', 'last_found_at', 'coupon_used_at',
    )

    def has_add_permission(self, request):
        return False  # охота создаётся сама при первом заходе игрока во время ивента

    def changelist_view(self, request, extra_context=None):
        total = hunt_rules.TOTAL
        summary = {
            'participants': GiftHunt.objects.count(),
            'completed': GiftHunt.objects.filter(found_count__gte=total).count(),
            'coupons_used': GiftHunt.objects.filter(coupon_used_at__isnull=False).count(),
            'total': total,
        }
        return super().changelist_view(request, {**(extra_context or {}), 'gift_hunt_summary': summary})
