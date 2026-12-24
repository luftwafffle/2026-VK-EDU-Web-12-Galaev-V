from datetime import timedelta
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
import jwt

from .centrifugo import get_question_channel
from .context_processors import BEST_MEMBERS_CACHE_KEY, POPULAR_TAGS_CACHE_KEY, sidebar
from .models import Answer, Profile, Question, Tag
from .tasks import (
    publish_new_answer_to_centrifugo,
    send_new_answer_email,
    update_best_members_cache,
    update_popular_tags_cache,
)

LOCMEM_CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'hw5-tests',
    }
}


class QuestionsFormsAndAjaxTests(TestCase):
    def setUp(self):
        self.password = 'StrongPass_2026!'
        self.author = User.objects.create_user(
            username='q_author', email='author@example.com', password=self.password,
        )
        Profile.objects.create(user=self.author, nickname='Author')

        self.other = User.objects.create_user(
            username='other_user', email='other@example.com', password=self.password,
        )
        Profile.objects.create(user=self.other, nickname='Other')

        self.question = Question.objects.create(
            author=self.author,
            title='Как устроены формы в Django?',
            text='Расскажите про ModelForm и CSRF.',
        )
        self.answer1 = Answer.objects.create(
            question=self.question,
            author=self.other,
            text='Первый ответ.',
        )
        self.answer2 = Answer.objects.create(
            question=self.question,
            author=self.other,
            text='Второй ответ.',
        )
        Question.objects.filter(pk=self.question.pk).update(answers_count=2)

    # ---------- Ask (/ask/) ----------

    def test_ask_requires_login(self):
        response = self.client.get(reverse('ask'))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('ask')}")

    def test_ask_creates_question_and_tags_and_redirects(self):
        self.client.login(username='q_author', password=self.password)
        response = self.client.post(
            reverse('ask'),
            {
                'title': 'Новый вопрос по AJAX',
                'text': 'Подробности вопроса.',
                'tags': 'Python, django, python',
            },
        )
        created = Question.objects.get(title='Новый вопрос по AJAX')
        self.assertRedirects(response, created.get_absolute_url())
        self.assertEqual(set(created.tags.values_list('name', flat=True)), {'python', 'django'})
        self.assertTrue(Tag.objects.filter(name='python').exists())

    def test_ask_invalid_preserves_input(self):
        self.client.login(username='q_author', password=self.password)
        response = self.client.post(
            reverse('ask'),
            {'title': '   ', 'text': 'Сохранённый текст', 'tags': 'django'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Сохранённый текст')
        self.assertIn('title', response.context['form'].errors)

    # ---------- Answer (/question/<id>/) & Pagination Redirect ----------

    def test_unauthenticated_state_disables_controls_with_tooltips(self):
        response = self.client.get(self.question.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'title="Войдите, чтобы задать вопрос"')
        self.assertContains(response, 'title="Войдите, чтобы оценить вопрос"')
        self.assertContains(response, 'title="Войдите, чтобы оставить ответ"')
        self.assertNotContains(response, 'js-correct-answer')

    def test_add_answer_redirects_to_correct_page_and_anchor(self):
        # Создадим ещё 9 ответов с более высоким рейтингом, чтобы новый ответ (rating=0) попал на страницу 2.
        for i in range(9):
            Answer.objects.create(
                question=self.question,
                author=self.other,
                text=f'Популярный ответ {i}',
                rating=10,
            )
        Question.objects.filter(pk=self.question.pk).update(answers_count=11)

        self.client.login(username='other_user', password=self.password)
        response = self.client.post(
            self.question.get_absolute_url(),
            {'text': 'Мой новый ответ на второй странице'},
        )
        new_answer = Answer.objects.get(text='Мой новый ответ на второй странице')
        expected_url = f"{self.question.get_absolute_url()}?page=2#answer-{new_answer.pk}"
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], expected_url)

        self.question.refresh_from_db()
        self.assertEqual(self.question.answers_count, 12)

        page2 = self.client.get(f"{self.question.get_absolute_url()}?page=2")
        self.assertContains(page2, f'id="answer-{new_answer.pk}"')

    # ---------- AJAX: Likes / Dislikes ----------

    def test_vote_requires_post_and_authentication(self):
        get_resp = self.client.get(reverse('question_vote'))
        self.assertEqual(get_resp.status_code, 405)

        unauth_resp = self.client.post(
            reverse('question_vote'),
            {'question_id': self.question.pk, 'vote_type': 'like'},
        )
        self.assertEqual(unauth_resp.status_code, 401)
        self.assertFalse(unauth_resp.json()['ok'])

    def test_question_and_answer_vote_lifecycle_and_duplicate_error(self):
        self.client.login(username='other_user', password=self.password)

        # Лайк вопроса -> рейтинг +1
        r1 = self.client.post(
            reverse('question_vote'),
            {'question_id': self.question.pk, 'vote_type': 'like'},
        )
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()['rating'], 1)

        # Повторный лайк -> ошибка 400
        dup = self.client.post(
            reverse('question_vote'),
            {'question_id': self.question.pk, 'vote_type': 'like'},
        )
        self.assertEqual(dup.status_code, 400)
        self.assertFalse(dup.json()['ok'])

        # Смена лайка на дизлайк -> рейтинг -1
        r2 = self.client.post(
            reverse('question_vote'),
            {'question_id': self.question.pk, 'vote_type': 'dislike'},
        )
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()['rating'], -1)

        # Лайк ответа -> рейтинг +1
        a_resp = self.client.post(
            reverse('answer_vote'),
            {'answer_id': self.answer1.pk, 'vote_type': 'like'},
        )
        self.assertEqual(a_resp.status_code, 200)
        self.assertEqual(a_resp.json()['rating'], 1)

    # ---------- AJAX: Correct Answer ----------

    def test_correct_answer_only_allowed_for_question_author(self):
        self.client.login(username='other_user', password=self.password)
        forbidden = self.client.post(
            reverse('mark_correct_answer'),
            {'question_id': self.question.pk, 'answer_id': self.answer1.pk},
        )
        self.assertEqual(forbidden.status_code, 403)
        self.assertFalse(forbidden.json()['ok'])
        self.answer1.refresh_from_db()
        self.assertFalse(self.answer1.is_correct)

        # Автор вопроса отмечает answer1, затем переключает на answer2
        self.client.login(username='q_author', password=self.password)
        ok1 = self.client.post(
            reverse('mark_correct_answer'),
            {'question_id': self.question.pk, 'answer_id': self.answer1.pk},
        )
        self.assertEqual(ok1.status_code, 200)
        self.assertTrue(ok1.json()['is_correct'])
        self.answer1.refresh_from_db()
        self.assertTrue(self.answer1.is_correct)

        ok2 = self.client.post(
            reverse('mark_correct_answer'),
            {'question_id': self.question.pk, 'answer_id': self.answer2.pk},
        )
        self.assertEqual(ok2.status_code, 200)
        self.answer1.refresh_from_db()
        self.answer2.refresh_from_db()
        self.assertFalse(self.answer1.is_correct)
        self.assertTrue(self.answer2.is_correct)


class RedisCeleryAndSidebarCacheTests(TestCase):
    def test_redis_celery_and_smtp_settings_configured(self):
        self.assertEqual(settings.CACHES['default']['BACKEND'], 'django_redis.cache.RedisCache')
        self.assertEqual(settings.CELERY_BEAT_SCHEDULER, 'redbeat.RedBeatScheduler')
        self.assertEqual(
            len({settings.REDIS_CACHE_DB, settings.REDIS_BROKER_DB, settings.REDIS_BEAT_DB}),
            3,
        )
        self.assertIn('update-popular-tags-cache', settings.CELERY_BEAT_SCHEDULE)
        self.assertIn('update-best-members-cache', settings.CELERY_BEAT_SCHEDULE)
        self.assertEqual(settings.EMAIL_BACKEND, 'django.core.mail.backends.smtp.EmailBackend')

    @override_settings(CACHES=LOCMEM_CACHES)
    def test_popular_tags_3_months_and_best_members_1_week_with_cache_fallback(self):
        cache.clear()
        now = timezone.now()

        u_top = User.objects.create_user(username='u_top', password='x')
        Profile.objects.create(user=u_top, nickname='TopUser')
        u_second = User.objects.create_user(username='u_second', password='x')
        Profile.objects.create(user=u_second, nickname='SecondUser')
        u_old = User.objects.create_user(username='u_old', password='x')
        Profile.objects.create(user=u_old, nickname='OldUser')

        tag_recent = Tag.objects.create(name='recent-tag')
        tag_old = Tag.objects.create(name='old-tag')

        # Старый вопрос (4 месяца назад, высокий рейтинг): не должен попасть ни в теги за 3 мес, ни в участников за неделю.
        q_old = Question.objects.create(
            author=u_old,
            title='Старый вопрос',
            text='Очень старый текст',
            rating=500,
            created_at=now - timedelta(days=120),
        )
        q_old.tags.add(tag_old)

        # Свежие вопросы и ответы (за последнюю неделю).
        q_recent = Question.objects.create(
            author=u_second,
            title='Свежий вопрос',
            text='Текст свежего вопроса',
            rating=7,
            created_at=now - timedelta(days=2),
        )
        q_recent.tags.add(tag_recent)

        Answer.objects.create(
            question=q_recent,
            author=u_top,
            text='Очень полезный ответ',
            rating=15,
            created_at=now - timedelta(days=1),
        )

        factory = RequestFactory()
        req = factory.get('/')

        # Fallback: кэш пуст -> данные берутся из БД и кладутся в кэш.
        ctx = sidebar(req)
        self.assertEqual([t.name for t in ctx['popular_tags']], ['recent-tag'])
        self.assertEqual([u.username for u in ctx['best_members']], ['u_top', 'u_second'])

        # Повторный вызов берёт данные из кэша без единого SQL-запроса.
        with self.assertNumQueries(0):
            cached_ctx = sidebar(req)
        self.assertEqual([t.name for t in cached_ctx['popular_tags']], ['recent-tag'])
        self.assertEqual([u.username for u in cached_ctx['best_members']], ['u_top', 'u_second'])

        # Проверим пересчёт кэша через Celery-таски после добавления нового тега и участника.
        cache.delete(POPULAR_TAGS_CACHE_KEY)
        cache.delete(BEST_MEMBERS_CACHE_KEY)

        tag_more = Tag.objects.create(name='popular-tag')
        for idx in range(2):
            q = Question.objects.create(
                author=u_top,
                title=f'Ещё вопрос {idx}',
                text='Подробности',
                rating=5,
                created_at=now - timedelta(days=1),
            )
            q.tags.add(tag_more)

        update_popular_tags_cache()
        update_best_members_cache()

        with self.assertNumQueries(0):
            updated_ctx = sidebar(req)
        self.assertEqual(
            [t.name for t in updated_ctx['popular_tags']],
            ['popular-tag', 'recent-tag'],
        )
        self.assertEqual([u.username for u in updated_ctx['best_members']], ['u_top', 'u_second'])


class RealtimeCentrifugoAndEmailTasksTests(TestCase):
    def setUp(self):
        self.password = 'StrongPass_2026!'
        self.author = User.objects.create_user(
            username='question_owner',
            email='owner@example.com',
            password=self.password,
        )
        Profile.objects.create(user=self.author, nickname='OwnerNick')

        self.responder = User.objects.create_user(
            username='responder',
            email='responder@example.com',
            password=self.password,
        )
        Profile.objects.create(user=self.responder, nickname='ResponderNick')

        self.question = Question.objects.create(
            author=self.author,
            title='Как настроить Centrifugo и Celery?',
            text='Нужна помощь с real-time уведомлениями.',
        )

    def test_question_details_injects_valid_centrifugo_jwt_and_channel(self):
        # Гость получает валидный connection JWT с guest-* sub
        guest_resp = self.client.get(self.question.get_absolute_url())
        self.assertEqual(guest_resp.status_code, 200)
        guest_token = guest_resp.context['centrifugo_token']
        decoded_guest = jwt.decode(
            guest_token,
            settings.CENTRIFUGO_TOKEN_HMAC_SECRET_KEY,
            algorithms=['HS256'],
        )
        self.assertTrue(decoded_guest['sub'].startswith('guest-'))
        self.assertEqual(
            guest_resp.context['centrifugo_channel'],
            get_question_channel(self.question.pk),
        )

        # Авторизованный пользователь получает connection JWT со своим user.id в sub
        self.client.login(username='responder', password=self.password)
        auth_resp = self.client.get(self.question.get_absolute_url())
        decoded_auth = jwt.decode(
            auth_resp.context['centrifugo_token'],
            settings.CENTRIFUGO_TOKEN_HMAC_SECRET_KEY,
            algorithms=['HS256'],
        )
        self.assertEqual(decoded_auth['sub'], str(self.responder.pk))

    @patch('questions.forms.send_new_answer_email.delay')
    @patch('questions.forms.publish_new_answer_to_centrifugo.delay')
    def test_creating_answer_enqueues_centrifugo_and_email_celery_tasks(
        self,
        mock_centrifugo_delay,
        mock_email_delay,
    ):
        self.client.login(username='responder', password=self.password)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.question.get_absolute_url(),
                {'text': 'Мгновенный ответ через WebSocket!'},
            )
        self.assertEqual(response.status_code, 302)
        answer = Answer.objects.get(text='Мгновенный ответ через WebSocket!')
        mock_centrifugo_delay.assert_called_once_with(answer.pk)
        mock_email_delay.assert_called_once_with(answer.pk)

    @patch('questions.centrifugo.requests.post')
    def test_publish_new_answer_to_centrifugo_task_sends_http_publish(self, mock_post):
        mock_response = MagicMock()
        mock_response.json.return_value = {'result': {}}
        mock_response.raise_for_status.return_value = None
        mock_post.return_value = mock_response

        answer = Answer.objects.create(
            question=self.question,
            author=self.responder,
            text='Ответ для Centrifugo',
        )
        Question.objects.filter(pk=self.question.pk).update(answers_count=1)

        ok = publish_new_answer_to_centrifugo(answer.pk)
        self.assertTrue(ok)
        mock_post.assert_called_once()

        _, kwargs = mock_post.call_args
        self.assertEqual(kwargs['headers']['X-API-Key'], settings.CENTRIFUGO_API_KEY)
        self.assertEqual(kwargs['json']['channel'], get_question_channel(self.question.pk))
        payload = kwargs['json']['data']
        self.assertEqual(payload['id'], answer.pk)
        self.assertEqual(payload['author_name'], 'ResponderNick')
        self.assertEqual(payload['text'], 'Ответ для Centrifugo')
        self.assertEqual(payload['answers_label'], '1 ответ')

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_send_new_answer_email_task_notifies_question_author(self):
        answer = Answer.objects.create(
            question=self.question,
            author=self.responder,
            text='Проверьте настройки CELERY_BROKER_URL.',
        )
        sent = send_new_answer_email(answer.pk)
        self.assertTrue(sent)
        self.assertEqual(len(mail.outbox), 1)

        email_msg = mail.outbox[0]
        self.assertEqual(email_msg.to, ['owner@example.com'])
        self.assertIn(self.question.title, email_msg.subject)
        self.assertIn('ResponderNick', email_msg.body)
        self.assertIn('Проверьте настройки CELERY_BROKER_URL.', email_msg.body)
        self.assertIn(f'/question/{self.question.pk}/#answer-{answer.pk}', email_msg.body)


class FullTextSearchTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='searcher', password='StrongPass_2026!')
        self.q_containers = Question.objects.create(
            author=self.user,
            title='Настройка контейнеров Docker и Redis',
            text='Поднимаем сервисы базы данных и брокера сообщений.',
            rating=5,
        )
        self.q_body_match = Question.objects.create(
            author=self.user,
            title='Оптимизация фоновых воркеров',
            text='Запускаем несколько контейнеров Celery для рассылки писем.',
            rating=10,
        )
        self.q_unrelated = Question.objects.create(
            author=self.user,
            title='Вёрстка адаптивной сетки на CSS',
            text='Используем flexbox и гриды.',
            rating=20,
        )

    def test_fulltext_search_morphology_prefix_and_title_ranking(self):
        # Частичное слово (префикс «контейн») находит оба вопроса, причём совпадение в заголовке выше по рангу.
        resp = self.client.get(reverse('question_search'), {'q': 'контейн'})
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertTrue(payload['ok'])
        returned_ids = [item['id'] for item in payload['results']]
        self.assertEqual(returned_ids, [self.q_containers.pk, self.q_body_match.pk])

        # Морфология русского языка: форма «контейнеру» находит «контейнеров».
        morph_resp = self.client.get(reverse('question_search'), {'q': 'контейнеру'})
        morph_ids = [item['id'] for item in morph_resp.json()['results']]
        self.assertIn(self.q_containers.pk, morph_ids)

        # Несколько слов («контейн redis»): находится только вопрос с обоими словами.
        multi_resp = self.client.get(reverse('question_search'), {'q': 'контейн redis'})
        multi_ids = [item['id'] for item in multi_resp.json()['results']]
        self.assertEqual(multi_ids, [self.q_containers.pk])

    def test_fulltext_search_handles_empty_and_special_characters_safely(self):
        empty_resp = self.client.get(reverse('question_search'), {'q': '   '})
        self.assertEqual(empty_resp.status_code, 200)
        self.assertEqual(empty_resp.json()['results'], [])

        special_resp = self.client.get(reverse('question_search'), {'q': '?!@#$%^&*()_+'})
        self.assertEqual(special_resp.status_code, 200)
        self.assertEqual(special_resp.json()['results'], [])

        post_resp = self.client.post(reverse('question_search'), {'q': 'docker'})
        self.assertEqual(post_resp.status_code, 405)
