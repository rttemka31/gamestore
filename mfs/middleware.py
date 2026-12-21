"""Middleware магазина, которым нужна база (устройства входа — в sessions.py)."""
from django.core.cache import cache

from .models import deliver_due_gifts, expire_discounts


class ScheduledTasksMiddleware:
    """Не чаще раза в минуту снимает истёкшие скидки и вручает подарки, время которых пришло.
    Так не тратится запрос на каждую страницу, а отдельный планировщик не нужен."""
    CACHE_KEY = 'scheduled-tasks-checked'

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if cache.add(self.CACHE_KEY, True, 60):
            expire_discounts()
            deliver_due_gifts()
        return self.get_response(request)
