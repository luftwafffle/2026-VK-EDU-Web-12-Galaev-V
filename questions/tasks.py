import logging
from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
import requests

from .centrifugo import get_question_channel, publish_to_centrifugo, serialize_answer_event
from .models import Answer
from .sidebar import refresh_best_members_cache, refresh_popular_tags_cache

logger = logging.getLogger(__name__)


@shared_task(name='questions.tasks.update_popular_tags_cache')
def update_popular_tags_cache():
    """Периодический пересчёт кэша популярных тегов (за последние 3 месяца)."""
    tags = refresh_popular_tags_cache()
    return len(tags)


@shared_task(name='questions.tasks.update_best_members_cache')
def update_best_members_cache():
    """Периодический пересчёт кэша лучших пользователей (за последнюю неделю)."""
    members = refresh_best_members_cache()
    return len(members)


@shared_task(
    name='questions.tasks.publish_new_answer_to_centrifugo',
    autoretry_for=(requests.RequestException,),
    retry_backoff=True,
    max_retries=3,
)
def publish_new_answer_to_centrifugo(answer_id):
    """Отправляет уведомление о новом ответе в Centrifugo для страницы вопроса."""
    answer = (
        Answer.objects.select_related('question', 'author', 'author__profile')
        .filter(pk=answer_id)
        .first()
    )
    if answer is None:
        logger.warning('Ответ id=%s не найден для отправки в Centrifugo', answer_id)
        return False

    channel = get_question_channel(answer.question_id)
    data = serialize_answer_event(answer)
    publish_to_centrifugo(channel, data)
    return True


@shared_task(
    name='questions.tasks.send_new_answer_email',
    autoretry_for=(SMTPException, OSError),
    retry_backoff=True,
    max_retries=3,
)
def send_new_answer_email(answer_id):
    """Отправляет email-уведомление автору вопроса о появлении нового ответа."""
    answer = (
        Answer.objects.select_related(
            'question',
            'question__author',
            'question__author__profile',
            'author',
            'author__profile',
        )
        .filter(pk=answer_id)
        .first()
    )
    if answer is None:
        logger.warning('Ответ id=%s не найден для отправки email', answer_id)
        return False

    question = answer.question
    recipient_email = (question.author.email or '').strip()
    if not recipient_email:
        logger.info('У автора вопроса id=%s не указан email — пропуск отправки', question.pk)
        return False

    author_profile = getattr(answer.author, 'profile', None)
    answer_author_name = author_profile.display_name if author_profile else answer.author.username

    recipient_profile = getattr(question.author, 'profile', None)
    recipient_name = recipient_profile.display_name if recipient_profile else question.author.username

    answer_url = f"{settings.SITE_BASE_URL.rstrip('/')}{answer.get_page_url(per_page=10)}"
    subject = f'Новый ответ на ваш вопрос «{question.title}»'
    message = (
        f'Здравствуйте, {recipient_name}!\n\n'
        f'Пользователь {answer_author_name} оставил новый ответ на ваш вопрос '
        f'«{question.title}»:\n\n'
        f'{answer.text}\n\n'
        f'Посмотреть ответ: {answer_url}\n'
    )

    sent_count = send_mail(
        subject=subject,
        message=message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[recipient_email],
        fail_silently=False,
    )
    return bool(sent_count)
