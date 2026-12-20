from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Answer, Profile, Question, Tag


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
