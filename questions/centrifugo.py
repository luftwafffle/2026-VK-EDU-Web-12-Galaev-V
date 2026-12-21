import time
import uuid

from django.conf import settings
from django.templatetags.static import static
from django.utils import formats, timezone
from django.utils.translation import override as translation_override
import jwt
import requests


def get_question_channel(question_id):
    return f'{settings.CENTRIFUGO_NAMESPACE}:question_{question_id}'


def generate_centrifugo_token(user):
    """Генерирует connection JWT для клиента Centrifugo (HS256)."""
    now = int(time.time())
    if getattr(user, 'is_authenticated', False):
        subject = str(user.pk)
    else:
        subject = f'guest-{uuid.uuid4().hex[:12]}'

    payload = {
        'sub': subject,
        'iat': now,
        'exp': now + settings.CENTRIFUGO_TOKEN_TTL,
    }
    return jwt.encode(
        payload,
        settings.CENTRIFUGO_TOKEN_HMAC_SECRET_KEY,
        algorithm='HS256',
    )


def serialize_answer_event(answer):
    """Формирует JSON-событие нового ответа для рассылки через Centrifugo."""
    author = answer.author
    profile = getattr(author, 'profile', None)
    author_name = profile.display_name if profile else author.username
    author_avatar_url = profile.avatar_url if profile else static(settings.DEFAULT_AVATAR)

    with translation_override(settings.LANGUAGE_CODE):
        created_at_str = formats.date_format(
            timezone.localtime(answer.created_at),
            'j E Y, H:i',
        )

    question = answer.question
    return {
        'id': answer.pk,
        'question_id': answer.question_id,
        'question_author_id': question.author_id,
        'answers_count': question.answers_count,
        'answers_label': question.answers_label,
        'author_id': answer.author_id,
        'author_name': author_name,
        'author_avatar_url': author_avatar_url,
        'created_at': created_at_str,
        'rating': answer.rating,
        'is_correct': answer.is_correct,
        'text': answer.text,
        'page_url': answer.get_page_url(per_page=10),
    }


def publish_to_centrifugo(channel, data):
    """Отправляет сообщение в HTTP API сервера Centrifugo (/api/publish)."""
    url = f"{settings.CENTRIFUGO_API_URL.rstrip('/')}/publish"
    headers = {
        'Content-Type': 'application/json',
        'X-API-Key': settings.CENTRIFUGO_API_KEY,
    }
    response = requests.post(
        url,
        json={'channel': channel, 'data': data},
        headers=headers,
        timeout=5,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get('error'):
        raise RuntimeError(f"Ошибка Centrifugo API: {payload['error']}")
    return payload
