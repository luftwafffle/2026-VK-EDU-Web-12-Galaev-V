from django.contrib.auth.models import User
from django.core.cache import cache
from django.db.models import Count

from .models import Tag

SIDEBAR_CACHE_KEY = 'sidebar'
SIDEBAR_CACHE_TIMEOUT = 60 * 5


def sidebar(request):
    """Популярные теги и лучшие пользователи для сайдбара (кэшируются на 5 минут)."""
    data = cache.get(SIDEBAR_CACHE_KEY)
    if data is None:
        data = {
            'popular_tags': list(
                Tag.objects.annotate(questions_total=Count('questions'))
                .order_by('-questions_total', 'name')[:10]
            ),
            'best_members': list(
                User.objects.select_related('profile')
                .annotate(answers_total=Count('answers'))
                .order_by('-answers_total', 'id')[:5]
            ),
        }
        cache.set(SIDEBAR_CACHE_KEY, data, SIDEBAR_CACHE_TIMEOUT)
    return data
