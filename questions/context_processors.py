from .sidebar import (
    BEST_MEMBERS_CACHE_KEY,
    POPULAR_TAGS_CACHE_KEY,
    get_best_members,
    get_popular_tags,
)

__all__ = (
    'POPULAR_TAGS_CACHE_KEY',
    'BEST_MEMBERS_CACHE_KEY',
    'sidebar',
)


def sidebar(request):
    """Популярные теги и лучшие пользователи для правой колонки (из кэша с fallback в БД)."""
    return {
        'popular_tags': get_popular_tags(),
        'best_members': get_best_members(),
    }
