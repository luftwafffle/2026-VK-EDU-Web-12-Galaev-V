from collections import defaultdict
from datetime import timedelta
import logging

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db.models import Count, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from redis.exceptions import RedisError

from .models import Answer, Question, Tag

logger = logging.getLogger(__name__)

POPULAR_TAGS_CACHE_KEY = 'sidebar:popular_tags'
BEST_MEMBERS_CACHE_KEY = 'sidebar:best_members'

POPULAR_TAGS_PERIOD_DAYS = 90
BEST_MEMBERS_PERIOD_DAYS = 7
POPULAR_TAGS_LIMIT = 10
BEST_MEMBERS_LIMIT = 10


def compute_popular_tags(now=None):
    """10 тегов с наибольшим количеством вопросов за последние 3 месяца."""
    since = (now or timezone.now()) - timedelta(days=POPULAR_TAGS_PERIOD_DAYS)
    return list(
        Tag.objects.filter(questions__created_at__gte=since)
        .annotate(questions_total=Count('questions'))
        .order_by('-questions_total', 'name')[:POPULAR_TAGS_LIMIT]
    )


def compute_best_members(now=None):
    """
    10 пользователей, задавших самые популярные вопросы или давших
    самые популярные ответы за последнюю неделю.
    """
    since = (now or timezone.now()) - timedelta(days=BEST_MEMBERS_PERIOD_DAYS)

    rating_by_user = defaultdict(int)
    count_by_user = defaultdict(int)

    question_stats = (
        Question.objects.filter(created_at__gte=since)
        .values('author_id')
        .annotate(total_rating=Coalesce(Sum('rating'), 0), items_count=Count('id'))
    )
    for row in question_stats:
        uid = row['author_id']
        rating_by_user[uid] += row['total_rating']
        count_by_user[uid] += row['items_count']

    answer_stats = (
        Answer.objects.filter(created_at__gte=since)
        .values('author_id')
        .annotate(total_rating=Coalesce(Sum('rating'), 0), items_count=Count('id'))
    )
    for row in answer_stats:
        uid = row['author_id']
        rating_by_user[uid] += row['total_rating']
        count_by_user[uid] += row['items_count']

    if not count_by_user:
        return []

    top_user_ids = sorted(
        count_by_user.keys(),
        key=lambda uid: (-rating_by_user[uid], -count_by_user[uid], uid),
    )[:BEST_MEMBERS_LIMIT]

    users_by_id = {
        user.pk: user
        for user in User.objects.select_related('profile').filter(pk__in=top_user_ids)
    }
    return [users_by_id[uid] for uid in top_user_ids if uid in users_by_id]


def refresh_popular_tags_cache(now=None):
    tags = compute_popular_tags(now=now)
    try:
        cache.set(POPULAR_TAGS_CACHE_KEY, tags, settings.SIDEBAR_CACHE_TIMEOUT)
    except RedisError:
        logger.warning('Не удалось сохранить popular_tags в Redis', exc_info=True)
    return tags


def refresh_best_members_cache(now=None):
    members = compute_best_members(now=now)
    try:
        cache.set(BEST_MEMBERS_CACHE_KEY, members, settings.SIDEBAR_CACHE_TIMEOUT)
    except RedisError:
        logger.warning('Не удалось сохранить best_members в Redis', exc_info=True)
    return members


def get_popular_tags():
    try:
        tags = cache.get(POPULAR_TAGS_CACHE_KEY)
    except RedisError:
        logger.warning('Не удалось прочитать popular_tags из Redis, читаем из БД', exc_info=True)
        return compute_popular_tags()
    if tags is None:
        tags = refresh_popular_tags_cache()
    return tags


def get_best_members():
    try:
        members = cache.get(BEST_MEMBERS_CACHE_KEY)
    except RedisError:
        logger.warning('Не удалось прочитать best_members из Redis, читаем из БД', exc_info=True)
        return compute_best_members()
    if members is None:
        members = refresh_best_members_cache()
    return members
