import logging
import re

from django import forms
from django.db import transaction
from django.db.models import F

from core.forms import StyledFormMixin

from .models import Answer, AnswerLike, LikeValue, Question, QuestionLike, Tag
from .tasks import publish_new_answer_to_centrifugo, send_new_answer_email

logger = logging.getLogger(__name__)


def _enqueue_new_answer_tasks(answer_id):
    for task in (publish_new_answer_to_centrifugo, send_new_answer_email):
        try:
            task.delay(answer_id)
        except Exception:
            logger.exception('Не удалось поставить задачу %s в очередь для answer_id=%s', task.name, answer_id)


class AskForm(StyledFormMixin, forms.ModelForm):
    title = forms.CharField(
        label='Title',
        max_length=255,
        widget=forms.TextInput(attrs={
            'id': 'ask-title-input',
            'placeholder': 'Введите заголовок вопроса',
        }),
    )
    text = forms.CharField(
        label='Text',
        widget=forms.Textarea(attrs={
            'id': 'ask-text-input',
            'placeholder': 'Подробно опишите ваш вопрос',
        }),
    )
    tags = forms.CharField(
        label='Tags',
        max_length=255,
        widget=forms.TextInput(attrs={
            'id': 'ask-tags-input',
            'placeholder': 'Введите теги через запятую или пробел (например: python, django)',
        }),
    )

    class Meta:
        model = Question
        fields = ('title', 'text')

    def __init__(self, *args, author=None, **kwargs):
        self.author = author
        super().__init__(*args, **kwargs)

    def clean_title(self):
        title = self.cleaned_data['title'].strip()
        if not title:
            raise forms.ValidationError('Заголовок вопроса не может быть пустым.')
        return title

    def clean_text(self):
        text = self.cleaned_data['text'].strip()
        if not text:
            raise forms.ValidationError('Текст вопроса не может быть пустым.')
        return text

    def clean_tags(self):
        raw_tags = self.cleaned_data.get('tags', '').strip()
        seen = set()
        tag_names = []
        for token in re.split(r'[,\s]+', raw_tags):
            name = token.strip().lower()
            if not name:
                continue
            if '/' in name:
                raise forms.ValidationError('Название тега не должно содержать символ «/».')
            if len(name) > 64:
                raise forms.ValidationError('Длина одного тега не должна превышать 64 символа.')
            if name not in seen:
                seen.add(name)
                tag_names.append(name)

        if not tag_names:
            raise forms.ValidationError('Укажите хотя бы один тег.')
        if len(tag_names) > 10:
            raise forms.ValidationError('Можно указать не более 10 тегов.')
        return tag_names

    def save(self, commit=True):
        with transaction.atomic():
            question = super().save(commit=False)
            question.author = self.author
            if commit:
                question.save()
                tag_objs = [Tag.objects.get_or_create(name=name)[0] for name in self.cleaned_data['tags']]
                question.tags.set(tag_objs)
            return question


class AnswerForm(StyledFormMixin, forms.ModelForm):
    text = forms.CharField(
        label='Ваш ответ',
        widget=forms.Textarea(attrs={
            'id': 'answer-text-input',
            'class': 'user-answer-textarea',
            'placeholder': 'Расскажите всё, что знаете',
        }),
    )

    class Meta:
        model = Answer
        fields = ('text',)

    def __init__(self, *args, author=None, question=None, **kwargs):
        self.author = author
        self.question = question
        super().__init__(*args, **kwargs)

    def clean_text(self):
        text = self.cleaned_data['text'].strip()
        if not text:
            raise forms.ValidationError('Текст ответа не может быть пустым.')
        return text

    def save(self, commit=True):
        with transaction.atomic():
            answer = super().save(commit=False)
            answer.author = self.author
            answer.question = self.question
            if commit:
                answer.save()
                Question.objects.filter(pk=self.question.pk).update(
                    answers_count=F('answers_count') + 1,
                )
                answer_id = answer.pk
                transaction.on_commit(lambda: _enqueue_new_answer_tasks(answer_id))
            return answer


class QuestionVoteForm(forms.Form):
    VOTE_CHOICES = (
        ('like', 'Лайк'),
        ('dislike', 'Дизлайк'),
    )

    question_id = forms.IntegerField(min_value=1)
    vote_type = forms.ChoiceField(choices=VOTE_CHOICES)

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        self.question_obj = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        question_id = cleaned_data.get('question_id')
        vote_type = cleaned_data.get('vote_type')
        if question_id is None or not vote_type:
            return cleaned_data

        question = Question.objects.filter(pk=question_id).first()
        if question is None:
            raise forms.ValidationError('Вопрос не найден.')

        target_value = LikeValue.LIKE if vote_type == 'like' else LikeValue.DISLIKE
        existing = QuestionLike.objects.filter(user=self.user, question=question).first()
        if existing is not None and existing.value == target_value:
            raise forms.ValidationError('Вы уже поставили такую оценку этому вопросу.')

        self.question_obj = question
        cleaned_data['target_value'] = target_value
        return cleaned_data

    def save(self):
        target_value = self.cleaned_data['target_value']
        with transaction.atomic():
            question = Question.objects.select_for_update().get(pk=self.question_obj.pk)
            like_obj, created = QuestionLike.objects.get_or_create(
                user=self.user,
                question=question,
                defaults={'value': target_value},
            )
            if created:
                delta = target_value
            else:
                delta = target_value - like_obj.value
                if delta != 0:
                    like_obj.value = target_value
                    like_obj.save(update_fields=['value'])

            if delta != 0:
                question.rating = F('rating') + delta
                question.save(update_fields=['rating'])
                question.refresh_from_db(fields=['rating'])

        return {
            'question_id': question.pk,
            'rating': question.rating,
            'user_vote': target_value,
        }


class AnswerVoteForm(forms.Form):
    VOTE_CHOICES = (
        ('like', 'Лайк'),
        ('dislike', 'Дизлайк'),
    )

    answer_id = forms.IntegerField(min_value=1)
    vote_type = forms.ChoiceField(choices=VOTE_CHOICES)

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        self.answer_obj = None
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        answer_id = cleaned_data.get('answer_id')
        vote_type = cleaned_data.get('vote_type')
        if answer_id is None or not vote_type:
            return cleaned_data

        answer = Answer.objects.filter(pk=answer_id).first()
        if answer is None:
            raise forms.ValidationError('Ответ не найден.')

        target_value = LikeValue.LIKE if vote_type == 'like' else LikeValue.DISLIKE
        existing = AnswerLike.objects.filter(user=self.user, answer=answer).first()
        if existing is not None and existing.value == target_value:
            raise forms.ValidationError('Вы уже поставили такую оценку этому ответу.')

        self.answer_obj = answer
        cleaned_data['target_value'] = target_value
        return cleaned_data

    def save(self):
        target_value = self.cleaned_data['target_value']
        with transaction.atomic():
            answer = Answer.objects.select_for_update().get(pk=self.answer_obj.pk)
            like_obj, created = AnswerLike.objects.get_or_create(
                user=self.user,
                answer=answer,
                defaults={'value': target_value},
            )
            if created:
                delta = target_value
            else:
                delta = target_value - like_obj.value
                if delta != 0:
                    like_obj.value = target_value
                    like_obj.save(update_fields=['value'])

            if delta != 0:
                answer.rating = F('rating') + delta
                answer.save(update_fields=['rating'])
                answer.refresh_from_db(fields=['rating'])

        return {
            'answer_id': answer.pk,
            'rating': answer.rating,
            'user_vote': target_value,
        }


class CorrectAnswerForm(forms.Form):
    question_id = forms.IntegerField(min_value=1)
    answer_id = forms.IntegerField(min_value=1)

    def __init__(self, *args, user=None, **kwargs):
        self.user = user
        self.question_obj = None
        self.answer_obj = None
        self.forbidden = False
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        question_id = cleaned_data.get('question_id')
        answer_id = cleaned_data.get('answer_id')
        if question_id is None or answer_id is None:
            return cleaned_data

        question = Question.objects.filter(pk=question_id).first()
        if question is None:
            raise forms.ValidationError('Вопрос не найден.')

        if question.author_id != self.user.id:
            self.forbidden = True
            raise forms.ValidationError(
                'Только автор вопроса может выбирать правильный ответ.',
                code='forbidden',
            )

        answer = Answer.objects.filter(pk=answer_id, question=question).first()
        if answer is None:
            raise forms.ValidationError('Ответ не принадлежит указанному вопросу или не существует.')

        self.question_obj = question
        self.answer_obj = answer
        return cleaned_data

    def save(self):
        with transaction.atomic():
            Question.objects.select_for_update().get(pk=self.question_obj.pk)
            answer = Answer.objects.select_for_update().get(pk=self.answer_obj.pk)
            new_state = not answer.is_correct
            if new_state:
                Answer.objects.filter(
                    question_id=self.question_obj.pk,
                    is_correct=True,
                ).exclude(pk=answer.pk).update(is_correct=False)
            answer.is_correct = new_state
            answer.save(update_fields=['is_correct', 'updated_at'])

        return {
            'question_id': self.question_obj.pk,
            'answer_id': answer.pk,
            'is_correct': answer.is_correct,
        }
