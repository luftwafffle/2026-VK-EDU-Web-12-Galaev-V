## Инструкция по запуску

Проект запускается через Docker Compose (Nginx + Gunicorn/Django + отдельный WSGI-сервис + PostgreSQL + Redis + Celery + Celery Beat + Centrifugo + MailDev) или локально.

### Требования

- Docker Desktop и Docker Compose
- Python 3.9+ для локального запуска

### Настройка окружения

Конфигурация хранится в переменных окружения. В репозитории есть пример `.env.example`,
на его основе создайте два файла рядом с `manage.py`:

```bash
cp .env.example .env.local    # локальный запуск: DB_HOST=localhost:5433, REDIS_HOST=localhost, EMAIL_HOST=localhost
cp .env.example .env.docker   # docker-compose:   DB_HOST=db:5432,       REDIS_HOST=redis,     EMAIL_HOST=maildev
```

Укажите в них собственные `SECRET_KEY`, пароль БД и секретные ключи Centrifugo (`CENTRIFUGO_TOKEN_HMAC_SECRET_KEY`, `CENTRIFUGO_API_KEY`). Файлы `.env.*` в git не попадают.

### Вариант 1. Docker Compose

```bash
docker compose up --build
```

Будут подняты сервисы:
- `db` — PostgreSQL 16 (данные в volume `pgdata`, порт на хосте `5433`);
- `redis` — Redis 7 (раздельные БД: `0` — кэш Django, `1` — брокер Celery, `2` — расписание RedBeat и результаты Celery);
- `centrifugo` — сервер real-time WebSocket-уведомлений (порт на хосте `8010`, конфиг `centrifugo/config.json`);
- `maildev` — локальный SMTP-сервер (`1025`) с веб-интерфейсом просмотра писем <http://localhost:1080/>;
- `questions` — веб-приложение Django под управлением **Gunicorn** (`gunicorn.conf.py`, 2 воркера, прямой порт <http://localhost:8000/>, `collectstatic` и миграции выполняются при старте);
- `simple_wsgi` — отдельный WSGI-скрипт без Django под управлением **Gunicorn** (`simple_wsgi.py`, `gunicorn_simple.conf.py`, <http://localhost:8081/>);
- `nginx` — веб-сервер **Nginx** (`nginx/quoi.conf`, порт <http://localhost/>): отдаёт `/uploads/` (с приоритетом `^~`) и статику (`static/`, в т.ч. <http://localhost/sample.html>) с `gzip`-сжатием и `Cache-Control` / `Expires`, а нестатические запросы проксирует на `upstream quoi_backend` с `proxy_cache`;
- `celery` — воркер фоновых задач (пересчёт кэша, публикация в Centrifugo, отправка email);
- `celerybeat` — планировщик периодических задач (`redbeat.RedBeatScheduler`).

Создать администратора и наполнить базу:

```bash
docker compose exec questions python manage.py createsuperuser
docker compose exec questions python manage.py fill_db 10000
```

Остановить: `Ctrl+C`; удалить контейнеры вместе с данными БД и Redis: `docker compose down -v`.

### Вариант 2. Локальный запуск

Инфраструктурные сервисы можно поднять через Docker Compose:

```bash
docker compose up -d db redis centrifugo maildev
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py fill_db 100
python manage.py collectstatic --noinput
gunicorn -c gunicorn.conf.py
# отдельный WSGI-скрипт без Django на localhost:8081:
gunicorn -c gunicorn_simple.conf.py
```

В отдельных терминалах запустите воркер и планировщик Celery:

```bash
celery -A app worker -l info
celery -A app beat -l info --scheduler redbeat.RedBeatScheduler
```

### Наполнение базы

```bash
python manage.py fill_db <ratio> [--seed N]
```

| Сущность | Количество |
|---|---|
| пользователи (+ профили) | ratio |
| теги | ratio |
| вопросы | ratio × 10 |
| ответы | ratio × 100 |
| оценки вопросов и ответов | ratio × 200 |

Используются Faker (`ru_RU`) и `bulk_create` пачками; рейтинги и счётчики ответов
пересчитываются одним `UPDATE` на таблицу, а полнотекстовый `search_vector` заполняется триггером PostgreSQL.

### django-debug-toolbar

Установлен и подключается только при `DEBUG=True`. Чтобы панель появилась, задайте
в `.env.local` / `.env.docker` `DEBUG_TOOLBAR=True` и перезапустите сервер.

### Список страниц и эндпоинтов

- `/` — новые вопросы
- `/hot/` — лучшие вопросы (по рейтингу)
- `/tag/<название_тега>/` — вопросы по тегу
- `/question/<id>/` — страница вопроса, ответы (с real-time обновлениями через Centrifugo) и форма добавления ответа
- `/ask/` — форма добавления вопроса (только для авторизованных)
- `/login/`, `/logout/`, `/signup/`, `/profile/` — авторизация, выход, регистрация и редактирование профиля с загрузкой аватарки (приложение `core`)
- `/api/questions/search/?q=<запрос>` — полнотекстовый поиск вопросов по заголовку и содержимому (GIN-индекс PostgreSQL, подсказки с debounce)
- `/api/questions/vote/`, `/api/answers/vote/`, `/api/answers/correct/` — AJAX-эндпоинты лайков/дизлайков и выбора правильного ответа
- `/admin/` — административная панель

Несуществующий вопрос, тег или номер страницы → 404. На пустой базе выводится
«Пока нет ни одного вопроса / ответа».

### Веб-серверы и нагрузочное тестирование (ДЗ 6)

- `gunicorn.conf.py` — конфигурация Gunicorn для запуска `app.wsgi:application` с **2 воркерами** на порту `8000`.
- `simple_wsgi.py` и `gunicorn_simple.conf.py` — автономный WSGI-скрипт без Django на `localhost:8081`, выводящий переданные `GET`- и `POST`-параметры:
  ```bash
  curl -X POST "http://localhost:8081/?a=1&b=2" -d "user=pupkin&role=student"
  ```
- `nginx/quoi.conf` (45 строк, лимит ≤ 50) — раздача `/uploads/` (`location ^~ /uploads/`, приоритетнее регулярных выражений статики) и статики из `static/` (`gzip`, `expires 30d`), `upstream quoi_backend`, проксирование динамики и `proxy_cache` (заголовок `X-Cache-Status: MISS/HIT/BYPASS`).
- `benchmarks/ab_results.md` — полный вывод утилиты `ab` по 5 сценариям на документах одинакового размера (`54 793` байта) и сравнение производительности: статика через Nginx быстрее динамики WSGI в **13.43×**, а `proxy_cache` ускоряет проксируемую динамику в **16.46×**.
