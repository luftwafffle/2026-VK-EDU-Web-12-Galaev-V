"""
Настройки проекта.

Вся конфигурация берётся из переменных окружения / .env-файла:
- локально читается .env.local;
- в docker-compose переменные приходят из .env.docker (env_file), файл не читается.
Путь к файлу можно переопределить переменной ENV_FILE.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env():
    explicit = os.environ.get('ENV_FILE')
    env_path = BASE_DIR / (explicit or '.env.local')
    if env_path.exists():
        # override=False: переменные, уже заданные окружением (docker), важнее файла.
        load_dotenv(env_path, override=False)


_load_env()


def env(name, default=None, required=False):
    value = os.environ.get(name, default)
    if isinstance(value, str):
        value = value.strip()
    if required and not value:
        raise ImproperlyConfigured(f'Задай переменную окружения {name} (см. .env.example)')
    return value


def env_bool(name, default='False'):
    return env(name, default).lower() in {'1', 'true', 'yes', 'on'}


def env_list(name, default=''):
    return [item.strip() for item in env(name, default).split(',') if item.strip()]


SECRET_KEY = env('SECRET_KEY', required=True)
DEBUG = env_bool('DEBUG')
ALLOWED_HOSTS = env_list('ALLOWED_HOSTS', 'localhost,127.0.0.1')
SITE_BASE_URL = env('SITE_BASE_URL', 'http://localhost:8000')


INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.postgres',
    'core',
    'questions',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'app.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.template.context_processors.media',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'questions.context_processors.sidebar',
            ],
        },
    },
]

WSGI_APPLICATION = 'app.wsgi.application'


# ---------- База данных: PostgreSQL ----------

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': env('DB_NAME', required=True),
        'USER': env('DB_USER', required=True),
        'PASSWORD': env('DB_PASSWORD', required=True),
        'HOST': env('DB_HOST', 'localhost'),
        'PORT': env('DB_PORT', '5432'),
        'CONN_MAX_AGE': int(env('DB_CONN_MAX_AGE', '60')),
    }
}


# ---------- Локализация (админка на русском) ----------

LANGUAGE_CODE = 'ru'
TIME_ZONE = 'Europe/Moscow'
USE_I18N = True
USE_TZ = True


# ---------- Redis: кэш, брокер Celery и расписание Celery Beat ----------

REDIS_HOST = env('REDIS_HOST', 'localhost')
REDIS_PORT = int(env('REDIS_PORT', '6379'))
REDIS_CACHE_DB = int(env('REDIS_CACHE_DB', '0'))
REDIS_BROKER_DB = int(env('REDIS_BROKER_DB', '1'))
REDIS_BEAT_DB = int(env('REDIS_BEAT_DB', '2'))
REDIS_CACHE_TIMEOUT = int(env('REDIS_CACHE_TIMEOUT', str(60 * 10)))

if len({REDIS_CACHE_DB, REDIS_BROKER_DB, REDIS_BEAT_DB}) != 3:
    raise ImproperlyConfigured(
        'REDIS_CACHE_DB, REDIS_BROKER_DB и REDIS_BEAT_DB должны использовать разные номера баз Redis.'
    )

CACHES = {
    'default': {
        'BACKEND': 'django_redis.cache.RedisCache',
        'LOCATION': f'redis://{REDIS_HOST}:{REDIS_PORT}/{REDIS_CACHE_DB}',
        'OPTIONS': {'CLIENT_CLASS': 'django_redis.client.DefaultClient'},
        'TIMEOUT': REDIS_CACHE_TIMEOUT,
    }
}

CELERY_BROKER_URL = f'redis://{REDIS_HOST}:{REDIS_PORT}/{REDIS_BROKER_DB}'
CELERY_RESULT_BACKEND = f'redis://{REDIS_HOST}:{REDIS_PORT}/{REDIS_BEAT_DB}'
CELERY_BEAT_SCHEDULER = 'redbeat.RedBeatScheduler'
CELERY_REDBEAT_REDIS_URL = f'redis://{REDIS_HOST}:{REDIS_PORT}/{REDIS_BEAT_DB}'
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True

SIDEBAR_POPULAR_TAGS_INTERVAL = int(env('SIDEBAR_POPULAR_TAGS_INTERVAL', '300'))
SIDEBAR_BEST_MEMBERS_INTERVAL = int(env('SIDEBAR_BEST_MEMBERS_INTERVAL', '300'))
SIDEBAR_CACHE_TIMEOUT = int(env('SIDEBAR_CACHE_TIMEOUT', '900'))

CELERY_BEAT_SCHEDULE = {
    'update-popular-tags-cache': {
        'task': 'questions.tasks.update_popular_tags_cache',
        'schedule': SIDEBAR_POPULAR_TAGS_INTERVAL,
    },
    'update-best-members-cache': {
        'task': 'questions.tasks.update_best_members_cache',
        'schedule': SIDEBAR_BEST_MEMBERS_INTERVAL,
    },
}


# ---------- Centrifugo ----------

CENTRIFUGO_TOKEN_HMAC_SECRET_KEY = env('CENTRIFUGO_TOKEN_HMAC_SECRET_KEY', required=True)
CENTRIFUGO_API_KEY = env('CENTRIFUGO_API_KEY', required=True)
CENTRIFUGO_API_URL = env('CENTRIFUGO_API_URL', 'http://localhost:8010/api')
CENTRIFUGO_WS_URL = env('CENTRIFUGO_WS_URL', 'ws://localhost:8010/connection/websocket')
CENTRIFUGO_NAMESPACE = env('CENTRIFUGO_NAMESPACE', 'questions')
CENTRIFUGO_TOKEN_TTL = int(env('CENTRIFUGO_TOKEN_TTL', '3600'))


# ---------- Email / SMTP ----------

EMAIL_BACKEND = env('EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend')
EMAIL_HOST = env('EMAIL_HOST', 'localhost')
EMAIL_PORT = int(env('EMAIL_PORT', '1025'))
EMAIL_HOST_USER = env('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = env('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = env_bool('EMAIL_USE_TLS', 'False')
DEFAULT_FROM_EMAIL = env('DEFAULT_FROM_EMAIL', 'noreply@quoi.local')


AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# ---------- Авторизация и CSRF ----------

LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/'
CSRF_FAILURE_VIEW = 'core.views.csrf_failure'


# ---------- Статика и медиа ----------

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'static'
STATICFILES_DIRS = [BASE_DIR / 'questions' / 'static']
SERVE_STATIC = env_bool('SERVE_STATIC', 'True')

MEDIA_URL = '/uploads/'
MEDIA_ROOT = BASE_DIR / 'uploads'

DEFAULT_AVATAR = 'questions/img/pfp.jpg'
AVATAR_MAX_SIZE_MB = 5
AVATAR_MAX_SIZE = AVATAR_MAX_SIZE_MB * 1024 * 1024
AVATAR_ALLOWED_EXTENSIONS = ('jpg', 'jpeg', 'png', 'gif', 'webp')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# ---------- django-debug-toolbar ----------
# Подключается только при DEBUG=True и только если явно включён DEBUG_TOOLBAR=True
# (по умолчанию выключен, чтобы панель не мешала при обычной работе с сайтом).

DEBUG_TOOLBAR = DEBUG and env_bool('DEBUG_TOOLBAR')

if DEBUG_TOOLBAR:
    try:
        import debug_toolbar  # noqa: F401
    except ImportError:
        pass
    else:
        INSTALLED_APPS.append('debug_toolbar')
        MIDDLEWARE.insert(0, 'debug_toolbar.middleware.DebugToolbarMiddleware')
        INTERNAL_IPS = ['127.0.0.1', 'localhost']
        # В docker запрос приходит не с 127.0.0.1, поэтому показываем панель всегда при DEBUG.
        DEBUG_TOOLBAR_CONFIG = {'SHOW_TOOLBAR_CALLBACK': lambda request: DEBUG}
