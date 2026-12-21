"""Витрина: главная, каталог, страница игры, новости, поиск и 404."""
from datetime import date, datetime, time, timedelta
import json
import random
from urllib.request import urlopen

from django.core.cache import cache
from django.core.paginator import Paginator
from django.db.models import Avg, Count, DecimalField, Exists, ExpressionWrapper, F, OuterRef, Prefetch, Q, Subquery
from django.http import JsonResponse
from django.http.request import split_domain_port
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from ..models import Collection, Game, Genre, Gift, News, NewsLike, Profile, ReviewVote
from ..thumbnails import thumbnail_url
from .common import (
    _friend_profiles, _last_voters, _my_profile, _user_game_state, _voters_html, _with_likes, _with_nicknames,
)


CATALOG_PAGE_SIZE = 12
NEWS_PAGE_SIZE = 8


def custom_page_not_found(request, exception):
    return render(request, '404.html', status=404)


# Отсчёт недель для игры недели ведём от понедельника, чтобы смена была ровно в пн 0:00
FEATURED_EPOCH = date(2024, 1, 1)


def _featured_game_id(now=None):
    """Игра недели. Меняется каждый понедельник в 0:00 по времени сайта на следующую игру.

    Игры идут по кругу в перемешанном (но постоянном) порядке, поэтому подряд одна и та же
    игра не повторяется, а за полный круг покажутся все. Если в админке отмечено «Игра недели»
    хотя бы у двух игр, круг идёт только по ним; одна отметка ни на что не влияет, иначе
    игра недели застрянет на одной игре навсегда.
    """
    games = list(Game.objects.order_by('pk').values_list('pk', 'is_game_of_the_week'))
    flagged = [pk for pk, is_flagged in games if is_flagged]
    ids = flagged if len(flagged) >= 2 else [pk for pk, _ in games]
    if not ids:
        return None, ''

    random.Random('featured-order').shuffle(ids)
    today = timezone.localtime(now or timezone.now()).date()
    week_number = (today - FEATURED_EPOCH).days // 7

    monday_date = today + timedelta(days=7 - today.weekday())
    next_monday = timezone.make_aware(datetime.combine(monday_date, time.min))
    return ids[week_number % len(ids)], next_monday.isoformat()


def _pick_featured_game(now=None):
    """Сама игра недели (для главной) и время следующей смены."""
    game_id, next_rotation_iso = _featured_game_id(now)
    if game_id is None:
        return None, ''
    return Game.objects.get(pk=game_id), next_rotation_iso


HOME_COLLECTION_SIZE = 6  # столько игр подборки на главной, все — в каталоге
STORE_LINK_ICONS = {'free': 'gift', 'sale': 'tag', 'new': 'star'}  # разделы каталога в панели магазина


def home(request):
    collections = Collection.objects.prefetch_related(
        Prefetch('game_products', queryset=Game.objects.prefetch_related('genres'))
    )
    shown = []
    for collection in collections:
        games = list(collection.game_products.all())
        if games:  # подборки без игр не показываем, чтобы не было пустых секций
            collection.home_games = games[:HOME_COLLECTION_SIZE]
            shown.append(collection)
    featured_game, next_rotation_iso = _pick_featured_game()

    return render(request, 'store/index.html', {
        'featured_game': featured_game,
        'next_rotation_iso': next_rotation_iso,
        'collections': shown,
        'store_links': [('Все игры', '', 'grid')] + [
            (label, key, STORE_LINK_ICONS[key])
            for key, (label, _) in _catalog_categories().items() if key in STORE_LINK_ICONS
        ],
        **_user_game_state(request),
    })


CATALOG_SORTS = {
    'new': ('Сначала новые', ['-release_date', '-pk']),
    'price_asc': ('Сначала дешевле', ['final_price', 'title']),
    'price_desc': ('Сначала дороже', ['-final_price', 'title']),
    'discount': ('По размеру скидки', ['-discount', 'title']),
    'rating': ('По рейтингу', [F('avg_rating').desc(nulls_last=True), 'title']),
    'title': ('По названию', ['title']),
}


def _catalog_categories():
    """Автоматические категории каталога: ключ → (название, условие отбора)."""
    return {
        'free': ('Бесплатные', Q(price=0) | Q(discount__gte=100)),
        'sale': ('Со скидкой', Q(price__gt=0, discount__gt=0)),
        'exclusive': ('Эксклюзивы', Q(is_not_on_steam=True)),
        'new': ('Новинки', Q(release_date__gte=timezone.localdate() - timedelta(days=365))),
    }


def _catalog_category_options(categories, selected, hidden_ids=()):
    """Пункты меню категорий: подборки из админки и автоматические категории, в которых есть игры."""
    counts = Game.objects.exclude(pk__in=hidden_ids).aggregate(
        total=Count('pk'),
        **{key: Count('pk', filter=condition) for key, (_, condition) in categories.items()},
    )
    # Подборка только из бесплатных игр дублировала бы категорию «Бесплатные»,
    # поэтому в меню она появляется, лишь когда на неё перешли со страницы магазина
    collections = Collection.objects.annotate(
        games_count=Count('game_products', filter=Q(game_products__is_published=True) & ~Q(game_products__in=hidden_ids)),
        paid_count=Count('game_products', filter=Q(
            game_products__is_published=True, game_products__price__gt=0, game_products__discount__lt=100,
        )),
    ).filter(Q(paid_count__gt=0) | Q(slug=selected)).order_by('title')

    options = [{'value': '', 'label': 'Все игры', 'count': counts['total']}]
    options += [{'value': c.slug, 'label': c.title, 'count': c.games_count} for c in collections]
    options += [
        {'value': key, 'label': label, 'count': counts[key]}
        for key, (label, _) in categories.items() if counts[key]
    ]
    return options


def catalog(request):
    query = request.GET.get('q', '').strip()
    category = request.GET.get('category', '').strip()
    selected_genres = request.GET.getlist('genre')
    prefs = Profile.objects.filter(user=request.user).first() if request.user.is_authenticated else None

    sort = request.GET.get('sort')
    if sort not in CATALOG_SORTS:
        sort = prefs.default_catalog_sort if prefs and prefs.default_catalog_sort in CATALOG_SORTS else 'new'

    hidden_ids = []
    if prefs and prefs.hide_owned_in_catalog:
        hidden_ids = list(request.user.purchased_games.values_list('id', flat=True))

    games = Game.objects.exclude(pk__in=hidden_ids).prefetch_related('genres').annotate(
        final_price=ExpressionWrapper(
            F('price') * (100 - F('discount')) / 100,
            output_field=DecimalField(max_digits=12, decimal_places=2),
        ),
        avg_rating=Avg('reviews__rating'),
    )
    if query:
        games = games.filter(title__icontains=query)
    if selected_genres:
        # Подзапрос вместо JOIN: игра с двумя выбранными жанрами не задвоится
        games = games.filter(pk__in=Game.objects.filter(genres__slug__in=selected_genres).values('pk'))

    title = 'Каталог'
    categories = _catalog_categories()
    if category in categories:
        title, condition = categories[category]
        games = games.filter(condition)
    elif category:
        collection = Collection.objects.filter(slug=category).first()
        if collection:
            title = collection.title
            games = games.filter(collections=collection)
        else:
            category = ''

    page = Paginator(games.order_by(*CATALOG_SORTS[sort][1]), CATALOG_PAGE_SIZE).get_page(request.GET.get('page'))

    # Жанры: по умолчанию сначала самые популярные (больше игр), при равенстве — по алфавиту;
    # в настройках каталога можно выбрать просто алфавитный порядок
    genre_order = ('name',) if prefs and prefs.genre_sort == Profile.GenreSort.NAME else ('-games_count', 'name')
    genres = Genre.objects.annotate(
        games_count=Count('games', filter=Q(games__is_published=True) & ~Q(games__in=hidden_ids)),
    ).filter(games_count__gt=0).order_by(*genre_order)

    # Параметры фильтров без номера страницы — для ссылок пагинатора
    params = request.GET.copy()
    params.pop('page', None)

    return render(request, 'store/catalog.html', {
        'page': page,
        'title': title,
        'query': query,
        'category_options': _catalog_category_options(categories, category, hidden_ids),
        'selected_category': category,
        'genres': genres,
        'selected_genres': selected_genres,
        'owned_hidden': bool(hidden_ids),
        'has_filters': bool(query or category or selected_genres),
        'sort': sort,
        'sort_options': [(key, value[0]) for key, value in CATALOG_SORTS.items()],
        'filter_query': params.urlencode(),
        **_user_game_state(request),
    })


SIMILAR_GAMES_LIMIT = 6


def _similar_games(game, limit=SIMILAR_GAMES_LIMIT):
    """Похожие игры: сначала те, у которых больше общих жанров с этой, при равенстве — популярнее
    (больше владельцев), потом новее. Игр без общих жанров здесь нет — блок тогда просто не показывается."""
    genre_ids = [genre.pk for genre in game.genres.all()]
    if not genre_ids:
        return []
    return list(
        Game.objects.filter(pk__in=Game.objects.filter(genres__in=genre_ids).values('pk'))
        .exclude(pk=game.pk)
        .annotate(
            shared_genres=Count('genres', filter=Q(genres__in=genre_ids), distinct=True),
            popularity=Count('owners', distinct=True),
        )
        .prefetch_related('genres')
        .order_by('-shared_genres', '-popularity', '-release_date', '-pk')[:limit]
    )


def game_detail(request, game_id):
    # Черновик видят только администраторы — чтобы проверить страницу перед публикацией
    games = Game.all_objects if request.user.is_staff else Game.objects
    game = get_object_or_404(
        games.select_related('author').prefetch_related('genres', 'collections', 'screenshots'),
        pk=game_id,
    )

    # Положительные — 4–5 звёзд, отрицательные — 1–2; отзывы на 3 звезды видны только во «Всех»
    stats = game.reviews.aggregate(
        avg=Avg('rating'), count=Count('id'),
        positive=Count('id', filter=Q(rating__gte=4)), negative=Count('id', filter=Q(rating__lte=2)),
    )
    avg_rating = stats['avg'] or 0

    my_review = None
    if request.user.is_authenticated:
        my_review = game.reviews.filter(user=request.user).first()

    # Роль «Разработчик» у авторов отзывов, отметки «Полезно» / «Не полезно» и своя отметка
    # узнаются тем же запросом, а не отдельным на каждого
    reviews_sort = 'new' if request.GET.get('reviews') == 'new' else 'helpful'
    reviews_kind = request.GET.get('kind') if request.GET.get('kind') in ('positive', 'negative') else 'all'
    reviews_qs = game.reviews.select_related('user__profile').annotate(  # профиль — для аватарки
        user_is_developer=Exists(Game.objects.filter(author_id=OuterRef('user_id'))),
        up_count=Count('votes', filter=Q(votes__value=ReviewVote.UP)),
        down_count=Count('votes', filter=Q(votes__value=ReviewVote.DOWN)),
        my_vote=Subquery(ReviewVote.objects.filter(review=OuterRef('pk'), user_id=request.user.pk or 0).values('value')[:1]),
    )
    if reviews_kind == 'positive':
        reviews_qs = reviews_qs.filter(rating__gte=4)
    elif reviews_kind == 'negative':
        reviews_qs = reviews_qs.filter(rating__lte=2)
    # «Сначала полезные» — по разнице «полезно − не полезно». Порядок задаём явно:
    # в запросе с Count() Django не применяет ordering из Meta
    if reviews_sort == 'helpful':
        reviews_qs = reviews_qs.annotate(score=F('up_count') - F('down_count'))
        order = ('-score', '-up_count', '-created_at')
    else:
        order = ('-created_at',)
    reviews = list(reviews_qs.order_by(*order))
    voters = _last_voters(ReviewVote.objects.filter(value=ReviewVote.UP), 'review_id', [r.pk for r in reviews])
    for review in reviews:
        review.user._is_developer = review.user_is_developer
        review.last_voters = voters.get(review.pk, [])

    # Подарить можно только платную игру; друзья, у которых она уже есть (или уже запланирована
    # в подарок), показаны, но выбрать их нельзя. Первыми идут те, у кого игра в списке желаемого
    # (если этот список им открыт: он не скрыт и профиль не «Только я»)
    can_gift = request.user.is_authenticated and game.discounted_price > 0
    gift_friends, scheduled_gifts = [], []
    if can_gift:
        friends = _with_nicknames(request.user, _friend_profiles(_my_profile(request)))
        ids = [p.user_id for p in friends]
        owners = set(game.owners.filter(pk__in=ids).values_list('pk', flat=True))
        pending = set(Gift.objects.filter(game=game, receiver_id__in=ids, delivered=False)
                      .values_list('receiver_id', flat=True))
        wishing = set(game.wishlist_set.filter(user_id__in=ids).values_list('user_id', flat=True))
        gift_friends = sorted(
            ({'profile': p, 'owns': p.user_id in owners, 'scheduled': p.user_id in pending,
              'wants': (p.user_id in wishing and p.show_wishlist
                        and p.profile_visibility != Profile.Visibility.PRIVATE)} for p in friends),
            key=lambda f: (f['owns'] or f['scheduled'], not f['wants'],
                           (f['profile'].custom_nickname or f['profile'].user.username).casefold()),
        )
        scheduled_gifts = list(Gift.objects.filter(sender=request.user, game=game, delivered=False)
                               .select_related('receiver').order_by('deliver_at'))

    return render(request, 'store/game_detail.html', {
        'game': game,
        'reviews': reviews,
        'reviews_sort': reviews_sort,
        'reviews_kind': reviews_kind,
        'is_featured': _featured_game_id()[0] == game.pk,  # значок «Игра недели» у названия
        'reviews_positive': stats['positive'],
        'reviews_negative': stats['negative'],
        'avg_rating': avg_rating,
        'avg_percent': avg_rating / 5 * 100,
        'reviews_count': stats['count'],
        'my_review': my_review,
        'can_gift': can_gift,
        'gift_friends': gift_friends,
        'gift_available': any(not (f['owns'] or f['scheduled']) for f in gift_friends),
        'scheduled_gifts': scheduled_gifts,
        'gift_min_time': timezone.localtime().strftime('%Y-%m-%dT%H:%M'),
        'gift_wraps': Gift.Wrap.choices,
        'similar_games': _similar_games(game),
        **_user_game_state(request),
    })


def news(request):
    selected_category = request.GET.get('category', '').strip()
    selected_month = request.GET.get('month', '').strip()  # Ожидаем формат 'YYYY-MM'
    query = request.GET.get('q', '').strip()

    published = News.objects.filter(is_published=True)
    news_qs = published.order_by('-is_pinned', '-created_at', '-pk')

    # Фильтрация по категории
    if selected_category in dict(News.CATEGORY_CHOICES):
        news_qs = news_qs.filter(category=selected_category)
    else:
        selected_category = ''

    # Уникальные сочетания Месяц + Год, в которых есть новости
    archive_months = list(published.dates('created_at', 'month', order='DESC'))

    # Фильтрация по году и месяцу: принимаем только месяцы из архива
    selected_date = next((d for d in archive_months if d.strftime('%Y-%m') == selected_month), None)
    if selected_date:
        news_qs = news_qs.filter(created_at__year=selected_date.year, created_at__month=selected_date.month)
    else:
        selected_month = ''

    # Ищем в Python: LIKE в SQLite не умеет игнорировать регистр кириллицы, а новостей немного
    if query:
        needle = query.casefold()
        news_qs = [n for n in news_qs if needle in n.title.casefold() or needle in n.description.casefold()]

    page = Paginator(news_qs, NEWS_PAGE_SIZE).get_page(request.GET.get('page'))
    page.object_list = _with_likes(request, page.object_list)

    counts = dict(published.order_by().values_list('category').annotate(Count('id')))
    categories = [(code, label, counts.get(code, 0)) for code, label in News.CATEGORY_CHOICES]

    return render(request, 'store/news.html', {
        'page': page,
        'pinned_news': [n for n in page if n.is_pinned],
        'regular_news': [n for n in page if not n.is_pinned],
        'categories': categories,
        'total_count': sum(counts.values()),
        'archive_months': archive_months,
        'selected_category': selected_category,
        'selected_month': selected_month,
        'query': query,
        'has_filters': bool(selected_category or selected_month or query),
    })


def news_detail(request, pk):
    # Черновик видят только администраторы: так его можно проверить перед публикацией
    queryset = News.objects.all() if request.user.is_staff else News.objects.filter(is_published=True)
    item = get_object_or_404(queryset, pk=pk)
    _with_likes(request, [item])
    published = News.objects.filter(is_published=True)
    # pk различает новости, созданные в один и тот же момент
    same_moment = Q(created_at=item.created_at)

    return render(request, 'store/news_detail.html', {
        'item': item,
        'newer': published.filter(
            Q(created_at__gt=item.created_at) | (same_moment & Q(pk__gt=item.pk))
        ).order_by('created_at', 'pk').first(),
        'older': published.filter(
            Q(created_at__lt=item.created_at) | (same_moment & Q(pk__lt=item.pk))
        ).order_by('-created_at', '-pk').first(),
    })


@require_POST
def news_like(request, pk):
    """Ставит или снимает лайк новости."""
    if not request.user.is_authenticated:
        return JsonResponse({'status': 'login_required'}, status=401)
    item = get_object_or_404(News, pk=pk, is_published=True)
    like, created = NewsLike.objects.get_or_create(user=request.user, news=item)
    if not created:
        like.delete()
    count = item.likes.count()
    voters = _last_voters(NewsLike.objects.all(), 'news_id', [item.pk]).get(item.pk, [])
    return JsonResponse({'status': 'success', 'active': created, 'count': count,
                         'voters_html': _voters_html(voters, count)})


LOCAL_HOSTS = {'127.0.0.1', 'localhost', '[::1]'}
# cloudflared держит на этом компьютере сервер метрик на одном из этих портов; /quicktunnel отдаёт
# адрес быстрого туннеля (*.trycloudflare.com)
CLOUDFLARED_METRICS_PORTS = range(20241, 20246)
QUICK_TUNNEL_CACHE_KEY = 'quick-tunnel-url'


def _quick_tunnel_url():
    """Публичный адрес сайта через Cloudflare Tunnel, запущенный на этом компьютере, или ''."""
    url = cache.get(QUICK_TUNNEL_CACHE_KEY)
    if url is not None:
        return url
    url = ''
    for port in CLOUDFLARED_METRICS_PORTS:
        try:
            with urlopen(f'http://127.0.0.1:{port}/quicktunnel', timeout=0.25) as response:
                hostname = json.loads(response.read(4096)).get('hostname', '')
        except (OSError, ValueError, AttributeError):
            continue
        if hostname:
            url = f'https://{hostname}/'
            break
    cache.set(QUICK_TUNNEL_CACHE_KEY, url, 60)  # туннель перезапускают с новым адресом — проверяем раз в минуту
    return url


def site_link(request):
    """Ссылка на сайт для окна «Открыть на телефоне» в меню пользователя.

    Сайт открыт по публичному адресу — отдаём его же. Открыт на этом компьютере (127.0.0.1) — такая ссылка
    на телефоне не откроется, поэтому ищем адрес запущенного Cloudflare Tunnel; public=False, если его нет.
    """
    domain, _ = split_domain_port(request.get_host())
    if domain.endswith('.trycloudflare.com'):  # туннель всегда отдаёт сайт по HTTPS
        return JsonResponse({'url': f'https://{domain}/', 'public': True})
    if domain not in LOCAL_HOSTS:
        return JsonResponse({'url': request.build_absolute_uri('/'), 'public': True})
    tunnel = _quick_tunnel_url()
    if tunnel:
        return JsonResponse({'url': tunnel, 'public': True})
    return JsonResponse({'url': request.build_absolute_uri('/'), 'public': False})


def game_search_ajax(request):
    query = request.GET.get('q', '').strip()
    
    if len(query) < 2:
        return JsonResponse({'games': []})

    games = Game.objects.filter(title__icontains=query).prefetch_related('genres').order_by('title')[:5]
    results = []

    for game in games:
        results.append({
            'id': game.id,
            'title': game.title,
            'price': int(game.discounted_price),
            'old_price': int(game.price) if game.discount > 0 else None,
            'discount': game.discount,
            'cover_url': thumbnail_url(game.cover, '240'),
            'genres': ", ".join(g.name for g in game.genres.all()),
            'is_exclusive': game.is_not_on_steam,
        })

    return JsonResponse({'games': results})
