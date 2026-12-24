"""Конфигурационный файл Gunicorn для запуска простого WSGI-скрипта на порту 8081."""

import os

wsgi_app = 'simple_wsgi:application'
bind = os.environ.get('SIMPLE_WSGI_BIND', '0.0.0.0:8081')
workers = 2
worker_class = 'sync'
timeout = 30
accesslog = '-'
errorlog = '-'
loglevel = 'info'
