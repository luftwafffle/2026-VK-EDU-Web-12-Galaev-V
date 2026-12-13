"""
Наполнение БД тестовыми данными.

    python manage.py fill_db 10000

Добавляется:
    пользователей  = ratio        (+ профиль на каждого)
    тегов          = ratio
    вопросов       = ratio * 10
    ответов        = ratio * 100
    оценок         = ratio * 200  (поровну между вопросами и ответами)

Производительность:
    * только bulk_create пачками, никаких .save() в циклах;
    * пароль хэшируется один раз и переиспользуется;
    * Faker генерирует пул предложений, тексты собираются из пула (Faker на 1М
      текстов работал бы десятки минут);
    * рейтинги и счётчики ответов пересчитываются одним UPDATE ... (подзапрос)
      на таблицу, а не по объекту;
    * объекты не держатся в памяти целиком — генерируются и пишутся чанками.
"""

import random
import secrets
import time
from datetime import timedelta

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import IntegerField, OuterRef, Subquery, Sum, Count, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from faker import Faker

from questions.models import (
    Answer,
    AnswerLike,
    LikeValue,
    Profile,
    Question,
    QuestionLike,
    Tag,
)

CHUNK = 10_000
DATE_RANGE_SECONDS = 2 * 365 * 24 * 3600


class Command(BaseCommand):
    help = 'Наполняет базу тестовыми данными: fill_db [ratio]'

    def add_arguments(self, parser):
        parser.add_argument('ratio', type=int, help='коэффициент заполнения')
        parser.add_argument('--seed', type=int, default=None, help='seed для воспроизводимости')

    # ------------------------------------------------------------------ utils

    def log(self, msg):
        self.stdout.write(f'[{time.monotonic() - self.started:7.1f}s] {msg}')

    def chunks(self, total):
        for start in range(0, total, CHUNK):
            yield start, min(CHUNK, total - start)

    def random_date(self, not_before=None):
        now = self.now
        if not_before is None:
            return now - timedelta(seconds=random.randint(0, DATE_RANGE_SECONDS))
        span = max(int((now - not_before).total_seconds()), 1)
        return not_before + timedelta(seconds=random.randint(0, span))

    def random_text(self, min_sentences, max_sentences):
        return ' '.join(random.choices(self.sentences, k=random.randint(min_sentences, max_sentences)))

    # ----------------------------------------------------------------- handle

    def handle(self, *args, ratio, seed, **options):
        if ratio < 1:
            raise CommandError('ratio должен быть >= 1')
        if seed is not None:
            random.seed(seed)
            Faker.seed(seed)

        self.started = time.monotonic()
        self.now = timezone.now()
        self.fake = Faker('ru_RU')
        # Уникальный суффикс запуска: можно запускать команду повторно, не ловя
        # конфликты уникальности username / tag.name.
        self.run_id = secrets.token_hex(3)

        self.log('Генерирую пул текстов Faker...')
        self.sentences = [self.fake.sentence(nb_words=random.randint(4, 14)) for _ in range(5000)]
        self.titles = [self.fake.sentence(nb_words=random.randint(4, 9)).rstrip('.') + '?' for _ in range(5000)]

        user_ids = self.create_users(ratio)
        tag_ids = self.create_tags(ratio)
        question_ids, question_dates = self.create_questions(ratio * 10, user_ids, tag_ids)
        answer_ids = self.create_answers(ratio * 100, user_ids, question_ids, question_dates)
        self.create_likes(ratio * 200, user_ids, question_ids, answer_ids)
        self.recalc_counters()
        self.log(self.style.SUCCESS('Готово!'))

    # ------------------------------------------------------------------ users

    def create_users(self, total):
        self.log(f'Пользователи: {total}')
        password = make_password('password')  # один хэш на всех — PBKDF2 медленный
        user_ids = []
        for start, size in self.chunks(total):
            users = [
                User(
                    username=f'{self.fake.user_name()}_{self.run_id}_{start + i}'[:150],
                    first_name=self.fake.first_name(),
                    last_name=self.fake.last_name(),
                    email=self.fake.email(),
                    password=password,
                    date_joined=self.random_date(),
                )
                for i in range(size)
            ]
            with transaction.atomic():
                created = User.objects.bulk_create(users, batch_size=CHUNK)
                ids = [u.pk for u in created]
                if None in ids:  # backend без RETURNING — добираем id одним запросом
                    ids = list(
                        User.objects.filter(username__in=[u.username for u in users])
                        .values_list('pk', flat=True)
                    )
                Profile.objects.bulk_create(
                    [Profile(user_id=uid, nickname=self.fake.first_name()) for uid in ids],
                    batch_size=CHUNK,
                )
            user_ids.extend(ids)
        return user_ids

    # ------------------------------------------------------------------- tags

    def create_tags(self, total):
        self.log(f'Теги: {total}')
        words = list({self.fake.word().lower() for _ in range(min(total, 3000) * 2)})
        names = []
        for i in range(total):
            word = words[i % len(words)]
            # Первые len(words) тегов — «чистые» слова (если ещё не заняты), остальные с номером.
            names.append(word if i < len(words) else f'{word}-{i // len(words)}')
        existing = set(Tag.objects.filter(name__in=names).values_list('name', flat=True))
        names = [f'{n}-{self.run_id}' if n in existing else n for n in names]

        tag_ids = []
        for start, size in self.chunks(total):
            created = Tag.objects.bulk_create(
                [Tag(name=name) for name in names[start:start + size]], batch_size=CHUNK,
            )
            ids = [t.pk for t in created]
            if None in ids:
                ids = list(Tag.objects.filter(name__in=names[start:start + size]).values_list('pk', flat=True))
            tag_ids.extend(ids)
        return tag_ids

    # -------------------------------------------------------------- questions

    def create_questions(self, total, user_ids, tag_ids):
        self.log(f'Вопросы: {total}')
        question_ids, question_dates = [], []
        through = Question.tags.through
        for start, size in self.chunks(total):
            questions = []
            for _ in range(size):
                created_at = self.random_date()
                questions.append(Question(
                    author_id=random.choice(user_ids),
                    title=random.choice(self.titles),
                    text=self.random_text(2, 8),
                    created_at=created_at,
                ))
            with transaction.atomic():
                created = Question.objects.bulk_create(questions, batch_size=CHUNK)
                links = [
                    through(question_id=q.pk, tag_id=tag_id)
                    for q in created
                    for tag_id in random.sample(tag_ids, k=min(len(tag_ids), random.randint(1, 3)))
                ]
                through.objects.bulk_create(links, batch_size=CHUNK)
            question_ids.extend(q.pk for q in created)
            question_dates.extend(q.created_at for q in created)
            self.log(f'  ...{start + size}/{total}')
        return question_ids, question_dates

    # ---------------------------------------------------------------- answers

    def create_answers(self, total, user_ids, question_ids, question_dates):
        self.log(f'Ответы: {total}')
        answer_ids = []
        q_count = len(question_ids)
        for start, size in self.chunks(total):
            answers = []
            for _ in range(size):
                idx = random.randrange(q_count)
                answers.append(Answer(
                    question_id=question_ids[idx],
                    author_id=random.choice(user_ids),
                    text=self.random_text(1, 6),
                    is_correct=random.random() < 0.1,
                    created_at=self.random_date(not_before=question_dates[idx]),
                ))
            created = Answer.objects.bulk_create(answers, batch_size=CHUNK)
            answer_ids.extend(a.pk for a in created)
            if (start // CHUNK) % 10 == 9 or start + size == total:
                self.log(f'  ...{start + size}/{total}')
        return answer_ids

    # ------------------------------------------------------------------ likes

    @staticmethod
    def unique_pairs(count, left, right):
        """count уникальных пар (left, right) — ограничение unique_together."""
        count = min(count, len(left) * len(right))
        pairs = set()
        while len(pairs) < count:
            need = count - len(pairs)
            pairs.update(zip(random.choices(left, k=need), random.choices(right, k=need)))
        return list(pairs)

    @staticmethod
    def random_value():
        return LikeValue.LIKE if random.random() < 0.8 else LikeValue.DISLIKE

    def bulk_likes(self, model, fk_field, pairs):
        for start, size in self.chunks(len(pairs)):
            model.objects.bulk_create(
                [
                    model(user_id=user_id, **{fk_field: obj_id}, value=self.random_value(), created_at=self.random_date())
                    for user_id, obj_id in pairs[start:start + size]
                ],
                batch_size=CHUNK,
                # Пары уникальны среди новых пользователей, но на всякий случай
                # не падаем, если ограничение БД всё-таки сработает.
                ignore_conflicts=True,
            )

    def create_likes(self, total, user_ids, question_ids, answer_ids):
        q_total = total // 2
        q_pairs = self.unique_pairs(q_total, user_ids, question_ids)
        a_pairs = self.unique_pairs(total - len(q_pairs), user_ids, answer_ids)
        if len(q_pairs) + len(a_pairs) < total:
            self.stdout.write(self.style.WARNING(
                f'Уникальных пар (пользователь, объект) меньше, чем {total}; создаю {len(q_pairs) + len(a_pairs)}',
            ))
        self.log(f'Оценки вопросов: {len(q_pairs)}')
        self.bulk_likes(QuestionLike, 'question_id', q_pairs)
        self.log(f'Оценки ответов: {len(a_pairs)}')
        self.bulk_likes(AnswerLike, 'answer_id', a_pairs)

    # --------------------------------------------------------------- counters

    def recalc_counters(self):
        """Денормализованные rating / answers_count — по одному UPDATE на таблицу."""
        self.log('Пересчёт рейтингов и количества ответов...')
        zero = Value(0, output_field=IntegerField())

        def subquery_sum(model, fk):
            return Coalesce(Subquery(
                model.objects.filter(**{fk: OuterRef('pk')})
                .values(fk).annotate(total=Sum('value')).values('total')[:1],
                output_field=IntegerField(),
            ), zero)

        answers_count = Coalesce(Subquery(
            Answer.objects.filter(question=OuterRef('pk'))
            .values('question').annotate(total=Count('id')).values('total')[:1],
            output_field=IntegerField(),
        ), zero)

        with transaction.atomic():
            Question.objects.update(rating=subquery_sum(QuestionLike, 'question'), answers_count=answers_count)
            Answer.objects.update(rating=subquery_sum(AnswerLike, 'answer'))
