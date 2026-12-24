from pathlib import Path
import re
import uuid

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchQuery, SearchRank, SearchVectorField
from django.db import models
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone


def ru_plural(number, one, few, many):
    """1 ответ, 2 ответа, 5 ответов."""
    n = abs(number) % 100
    if 11 <= n <= 19:
        return many
    n %= 10
    if n == 1:
        return one
    if 2 <= n <= 4:
        return few
    return many


def avatar_upload_to(instance, filename):
    """Генерирует неперебираемый путь с UUID4: avatars/YYYY/MM/<uuid4>.<ext>."""
    ext = Path(filename).suffix.lower()
    if not ext or len(ext) > 10:
        ext = '.jpg'
    now = timezone.now()
    return f'avatars/{now:%Y/%m}/{uuid.uuid4().hex}{ext}'


class Profile(models.Model):
    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name='profile', verbose_name='пользователь',
    )
    avatar = models.ImageField(
        'аватар', upload_to=avatar_upload_to, blank=True, null=True,
    )
    nickname = models.CharField('никнейм', max_length=64, blank=True)

    class Meta:
        verbose_name = 'профиль'
        verbose_name_plural = 'профили'

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        return self.nickname or self.user.username

    @property
    def avatar_url(self):
        if self.avatar:
            return self.avatar.url
        return static(settings.DEFAULT_AVATAR)


class Tag(models.Model):
    name = models.CharField('название', max_length=64, unique=True)

    class Meta:
        verbose_name = 'тег'
        verbose_name_plural = 'теги'
        ordering = ('name',)

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('tag', args=[self.name])


class QuestionQuerySet(models.QuerySet):
    def with_related(self):
        # Автор + профиль одним JOIN-ом, теги — одним дополнительным запросом на страницу.
        return self.select_related('author', 'author__profile').prefetch_related('tags')

    def new(self):
        return self.with_related().order_by('-created_at', '-id')

    def best(self):
        return self.with_related().order_by('-rating', '-created_at', '-id')

    def by_tag(self, tag):
        return self.new().filter(tags=tag)

    def fulltext_search(self, raw_query):
        """Полнотекстовый поиск по заголовку и тексту вопроса через GIN-индекс."""
        tokens = [t for t in re.findall(r'[^\W_]+', raw_query or '', flags=re.UNICODE) if t]
        if not tokens:
            return self.none()

        combined_query = None
        for token in tokens[:10]:
            token_query = (
                SearchQuery(f'{token}:*', config='russian', search_type='raw')
                | SearchQuery(f'{token}:*', config='simple', search_type='raw')
            )
            combined_query = (
                token_query if combined_query is None else (combined_query & token_query)
            )

        return (
            self.filter(search_vector=combined_query)
            .annotate(search_rank=SearchRank(models.F('search_vector'), combined_query))
            .order_by('-search_rank', '-rating', '-created_at', '-id')
        )


class QuestionManager(models.Manager.from_queryset(QuestionQuerySet)):
    pass


class Question(models.Model):
    author = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='questions', verbose_name='автор',
    )
    title = models.CharField('заголовок', max_length=255)
    text = models.TextField('текст')
    tags = models.ManyToManyField(Tag, related_name='questions', blank=True, verbose_name='теги')
    created_at = models.DateTimeField('дата создания', default=timezone.now)
    updated_at = models.DateTimeField('дата изменения', auto_now=True)
    # Денормализованные счётчики: чтобы списки не делали COUNT/SUM по миллионам строк.
    rating = models.IntegerField('рейтинг', default=0)
    answers_count = models.PositiveIntegerField('количество ответов', default=0)
    search_vector = SearchVectorField('поисковый вектор', null=True, editable=False)

    objects = QuestionManager()

    class Meta:
        verbose_name = 'вопрос'
        verbose_name_plural = 'вопросы'
        indexes = [
            models.Index(fields=['-created_at', '-id'], name='question_new_idx'),
            models.Index(fields=['-rating', '-created_at', '-id'], name='question_best_idx'),
            GinIndex(fields=['search_vector'], name='question_search_gin_idx'),
        ]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse('question_details', args=[self.pk])

    @property
    def answers_label(self):
        word = ru_plural(self.answers_count, 'ответ', 'ответа', 'ответов')
        return f'{self.answers_count} {word}'


class AnswerQuerySet(models.QuerySet):
    def with_related(self):
        return self.select_related('author', 'author__profile')

    def for_question(self, question):
        return self.with_related().filter(question=question).order_by(
            '-is_correct', '-rating', 'created_at', 'id',
        )


class AnswerManager(models.Manager.from_queryset(AnswerQuerySet)):
    pass


class Answer(models.Model):
    question = models.ForeignKey(
        Question, on_delete=models.CASCADE, related_name='answers', verbose_name='вопрос',
    )
    author = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='answers', verbose_name='автор',
    )
    text = models.TextField('текст')
    is_correct = models.BooleanField('правильный ответ', default=False)
    created_at = models.DateTimeField('дата создания', default=timezone.now)
    updated_at = models.DateTimeField('дата изменения', auto_now=True)
    rating = models.IntegerField('рейтинг', default=0)

    objects = AnswerManager()

    class Meta:
        verbose_name = 'ответ'
        verbose_name_plural = 'ответы'
        indexes = [
            models.Index(
                fields=['question', '-is_correct', '-rating', 'created_at'],
                name='answer_question_order_idx',
            ),
        ]

    def __str__(self):
        return self.short_text

    @property
    def short_text(self):
        return self.text if len(self.text) <= 60 else f'{self.text[:57]}...'

    def get_page_url(self, per_page=10):
        """Возвращает URL нужной страницы пагинации ответов с якорем #answer-<id>."""
        same_correct_before = (
            models.Q(is_correct=self.is_correct, rating__gt=self.rating)
            | models.Q(is_correct=self.is_correct, rating=self.rating, created_at__lt=self.created_at)
            | models.Q(
                is_correct=self.is_correct,
                rating=self.rating,
                created_at=self.created_at,
                pk__lt=self.pk,
            )
        )
        condition = same_correct_before if self.is_correct else (models.Q(is_correct=True) | same_correct_before)
        before_count = Answer.objects.filter(question_id=self.question_id).filter(condition).count()
        page = before_count // per_page + 1
        base_url = reverse('question_details', args=[self.question_id])
        if page > 1:
            return f'{base_url}?page={page}#answer-{self.pk}'
        return f'{base_url}#answer-{self.pk}'

    def get_absolute_url(self):
        return self.get_page_url()


class LikeValue(models.IntegerChoices):
    LIKE = 1, 'нравится'
    DISLIKE = -1, 'не нравится'


class QuestionLike(models.Model):
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='question_likes', verbose_name='пользователь',
    )
    question = models.ForeignKey(
        Question, on_delete=models.CASCADE, related_name='likes', verbose_name='вопрос',
    )
    value = models.SmallIntegerField('оценка', choices=LikeValue.choices, default=LikeValue.LIKE)
    created_at = models.DateTimeField('дата', default=timezone.now)

    class Meta:
        verbose_name = 'оценка вопроса'
        verbose_name_plural = 'оценки вопросов'
        unique_together = ('user', 'question')

    def __str__(self):
        return f'{self.user_id} → вопрос {self.question_id}: {self.value:+d}'


class AnswerLike(models.Model):
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='answer_likes', verbose_name='пользователь',
    )
    answer = models.ForeignKey(
        Answer, on_delete=models.CASCADE, related_name='likes', verbose_name='ответ',
    )
    value = models.SmallIntegerField('оценка', choices=LikeValue.choices, default=LikeValue.LIKE)
    created_at = models.DateTimeField('дата', default=timezone.now)

    class Meta:
        verbose_name = 'оценка ответа'
        verbose_name_plural = 'оценки ответов'
        unique_together = ('user', 'answer')

    def __str__(self):
        return f'{self.user_id} → ответ {self.answer_id}: {self.value:+d}'
