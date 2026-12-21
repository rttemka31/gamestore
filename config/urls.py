"""Корневые адреса: админка, вход через соцсети (allauth) и сам магазин (mfs/urls.py)."""

import re

from allauth.socialaccount import providers
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

from mfs import views

# От allauth нужен только вход через соцсети: адреса провайдеров (accounts/google/...) и общие
# страницы соцвхода (accounts/3rdparty/...). Всё остальное в accounts/ — встроенные вход,
# регистрация и сброс пароля allauth — перехватывается и ведёт на страницы сайта.
SOCIAL_LOGIN_PREFIXES = '|'.join(
    ['3rdparty', 'social'] + [re.escape(provider.get_slug()) for provider in providers.registry.get_class_list()]
)

urlpatterns = [
    path('admin/stats/', views.admin_stats, name='admin_stats'),  # раньше admin/: иначе адрес заберёт админка
    path('admin/', admin.site.urls),
    re_path(rf'^accounts/(?!(?:{SOCIAL_LOGIN_PREFIXES})/)(?P<page>.*)$', views.allauth_page_redirect),
    path('accounts/', include('allauth.urls')), # Маршруты авторизации
    path('', include('mfs.urls')),
]

# Загруженные картинки (media/). static() работает только при DEBUG, поэтому при публичном запуске
# их отдаёт serve: отдельного веб-сервера для media нет
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
else:
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]

handler404 = 'mfs.views.custom_page_not_found'
