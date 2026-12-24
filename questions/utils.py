from django.core.paginator import Paginator
from django.http import Http404

from .models import AnswerLike, QuestionLike


def paginate(objects_list, request, per_page=20):
    """
    Пагинация для любых списков / QuerySet-ов.

    - ?page=abc или ?page=0  -> 404 (некорректный номер страницы);
    - ?page=999999           -> 404 (страницы не существует);
    - пустой список          -> одна пустая страница (для состояния пустоты).
    """
    paginator = Paginator(objects_list, per_page, allow_empty_first_page=True)
    raw_page = request.GET.get('page', '1')
    try:
        number = int(raw_page)
    except (TypeError, ValueError):
        raise Http404('Некорректный номер страницы')
    if number < 1 or number > paginator.num_pages:
        raise Http404('Такой страницы нет')
    page_obj = paginator.page(number)
    page_obj.elided_range = paginator.get_elided_page_range(number, on_each_side=2, on_ends=1)
    return page_obj


def attach_question_votes(questions, user):
    """Проставляет q.user_vote (+1 / -1 / 0) одним запросом на страницу."""
    items = list(questions)
    if not items:
        return items
    votes = {}
    if user and user.is_authenticated:
        votes = dict(
            QuestionLike.objects.filter(
                user=user,
                question_id__in=[q.pk for q in items],
            ).values_list('question_id', 'value')
        )
    for q in items:
        q.user_vote = votes.get(q.pk, 0)
    return items


def attach_answer_votes(answers, user):
    """Проставляет a.user_vote (+1 / -1 / 0) одним запросом на страницу."""
    items = list(answers)
    if not items:
        return items
    votes = {}
    if user and user.is_authenticated:
        votes = dict(
            AnswerLike.objects.filter(
                user=user,
                answer_id__in=[a.pk for a in items],
            ).values_list('answer_id', 'value')
        )
    for a in items:
        a.user_vote = votes.get(a.pk, 0)
    return items
