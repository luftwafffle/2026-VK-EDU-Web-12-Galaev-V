"""Конфигурационный файл Gunicorn для запуска Django-приложения (app.wsgi)."""

import os

wsgi_app = 'app.wsgi:application'
bind = os.environ.get('GUNICORN_BIND', '0.0.0.0:8000')
workers = 2
worker_class = 'sync'
timeout = 30
keepalive = 5
accesslog = os.environ.get('GUNICORN_ACCESS_LOG', '-')
errorlog = '-'
loglevel = os.environ.get('GUNICORN_LOG_LEVEL', 'info')
