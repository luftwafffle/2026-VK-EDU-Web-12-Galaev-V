## Инструкция по запуску

Проект можно запустить через Docker Compose (Django + PostgreSQL) или локально.

### Требования

- Docker Desktop и Docker Compose
- Python 3.9+ для локального запуска

### Настройка окружения

Конфигурация хранится в переменных окружения. В репозитории есть пример `.env.example`,
на его основе создайте два файла рядом с `manage.py`:

```bash
cp .env.example .env.local    # локальный запуск: DB_HOST=localhost, DB_PORT=5433
cp .env.example .env.docker   # docker-compose:   DB_HOST=db,        DB_PORT=5432
```

Укажите в них собственные `SECRET_KEY` и пароль БД. Файлы `.env.*` в git не попадают.

### Вариант 1. Docker Compose

```bash
docker compose up --build
```

Будут подняты два сервиса: `db` (PostgreSQL 16, данные в volume `pgdata`) и `questions` (Django).
Миграции применяются автоматически при старте. Сайт — <http://localhost:8000/>.

Создать администратора и наполнить базу:

```bash
docker compose exec questions python manage.py createsuperuser
docker compose exec questions python manage.py fill_db 10000
```

Остановить: `Ctrl+C`; удалить контейнеры вместе с данными БД: `docker compose down -v`.

### Вариант 2. Локальный запуск

PostgreSQL можно взять из compose (наружу проброшен на порт 5433):

```bash
docker compose up -d db
python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py fill_db 100
python manage.py runserver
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
пересчитываются одним `UPDATE` на таблицу.

### django-debug-toolbar

Установлен и подключается только при `DEBUG=True`. Чтобы панель появилась, задайте
в `.env.local` / `.env.docker` `DEBUG_TOOLBAR=True` и перезапустите сервер.

### Список страниц и эндпоинтов

- `/` — новые вопросы
- `/hot/` — лучшие вопросы (по рейтингу)
- `/tag/<название_тега>/` — вопросы по тегу
- `/question/<id>/` — страница вопроса, ответы и форма добавления ответа
- `/ask/` — форма добавления вопроса (только для авторизованных)
- `/login/`, `/logout/`, `/signup/`, `/profile/` — авторизация, выход, регистрация и редактирование профиля с загрузкой аватарки (приложение `core`)
- `/api/questions/vote/`, `/api/answers/vote/`, `/api/answers/correct/` — AJAX-эндпоинты лайков/дизлайков и выбора правильного ответа
- `/admin/` — административная панель

Несуществующий вопрос, тег или номер страницы → 404. На пустой базе выводится
«Пока нет ни одного вопроса / ответа».
