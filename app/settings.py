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


INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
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

CACHES = {
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'},
}


AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# ---------- Локализация (админка на русском) ----------

LANGUAGE_CODE = 'ru'
TIME_ZONE = 'Europe/Moscow'
USE_I18N = True
USE_TZ = True


# ---------- Авторизация и CSRF ----------

LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/'
CSRF_FAILURE_VIEW = 'core.views.csrf_failure'


# ---------- Статика и медиа ----------

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'static'
STATICFILES_DIRS = [BASE_DIR / 'questions' / 'static']

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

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
