from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from .centrifugo import generate_centrifugo_token, get_question_channel
from .forms import (
    AnswerForm,
    AnswerVoteForm,
    AskForm,
    CorrectAnswerForm,
    QuestionVoteForm,
)
from .models import Answer, Question, Tag
from .utils import attach_answer_votes, attach_question_votes, paginate


def index(request):
    page_obj = paginate(Question.objects.new(), request)
    attach_question_votes(page_obj.object_list, request.user)
    return render(request, 'questions/index.html', {'page_obj': page_obj})


def hot(request):
    page_obj = paginate(Question.objects.best(), request)
    attach_question_votes(page_obj.object_list, request.user)
    return render(request, 'questions/hot-questions.html', {'page_obj': page_obj})


def tag_questions(request, tag_name):
    tag = get_object_or_404(Tag, name=tag_name)
    page_obj = paginate(Question.objects.by_tag(tag), request)
    attach_question_votes(page_obj.object_list, request.user)
    return render(request, 'questions/tag.html', {'tag': tag, 'page_obj': page_obj})


def question_details(request, question_id):
    question = get_object_or_404(Question.objects.with_related(), pk=question_id)

    if request.method == 'POST':
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        form = AnswerForm(request.POST, author=request.user, question=question)
        if form.is_valid():
            answer = form.save()
            return redirect(answer.get_page_url(per_page=10))
    else:
        form = AnswerForm(author=request.user, question=question)

    attach_question_votes([question], request.user)
    page_obj = paginate(Answer.objects.for_question(question), request, per_page=10)
    attach_answer_votes(page_obj.object_list, request.user)
    return render(
        request,
        'questions/question_details.html',
        {
            'question': question,
            'page_obj': page_obj,
            'form': form,
            'centrifugo_ws_url': settings.CENTRIFUGO_WS_URL,
            'centrifugo_token': generate_centrifugo_token(request.user),
            'centrifugo_channel': get_question_channel(question.pk),
        },
    )


@login_required
def ask(request):
    if request.method == 'POST':
        form = AskForm(request.POST, author=request.user)
        if form.is_valid():
            question = form.save()
            return redirect(question.get_absolute_url())
    else:
        form = AskForm(author=request.user)
    return render(request, 'questions/ask.html', {'form': form})


def _ajax_guard(request):
    if request.method != 'POST':
        return JsonResponse(
            {'ok': False, 'error': 'Метод не поддерживается. Используйте POST.'},
            status=405,
        )
    if not request.user.is_authenticated:
        return JsonResponse(
            {
                'ok': False,
                'error': 'Войдите в аккаунт, чтобы выполнить это действие.',
                'login_url': settings.LOGIN_URL,
            },
            status=401,
        )
    return None


def _first_form_error(form):
    for errors in form.errors.values():
        if errors:
            return str(errors[0])
    return 'Некорректные входные данные.'


def question_vote(request):
    guard = _ajax_guard(request)
    if guard is not None:
        return guard

    form = QuestionVoteForm(request.POST, user=request.user)
    if not form.is_valid():
        return JsonResponse(
            {'ok': False, 'error': _first_form_error(form), 'errors': form.errors},
            status=400,
        )
    result = form.save()
    return JsonResponse({'ok': True, **result})


def answer_vote(request):
    guard = _ajax_guard(request)
    if guard is not None:
        return guard

    form = AnswerVoteForm(request.POST, user=request.user)
    if not form.is_valid():
        return JsonResponse(
            {'ok': False, 'error': _first_form_error(form), 'errors': form.errors},
            status=400,
        )
    result = form.save()
    return JsonResponse({'ok': True, **result})


def mark_correct_answer(request):
    guard = _ajax_guard(request)
    if guard is not None:
        return guard

    form = CorrectAnswerForm(request.POST, user=request.user)
    if not form.is_valid():
        status_code = 403 if form.forbidden else 400
        return JsonResponse(
            {'ok': False, 'error': _first_form_error(form), 'errors': form.errors},
            status=status_code,
        )
    result = form.save()
    return JsonResponse({'ok': True, **result})


def search_questions(request):
    if request.method != 'GET':
        return JsonResponse(
            {'ok': False, 'error': 'Метод не поддерживается. Используйте GET.'},
            status=405,
        )

    raw_query = (request.GET.get('q') or '').strip()
    if not raw_query:
        return JsonResponse({'ok': True, 'query': '', 'results': []})

    matched = Question.objects.fulltext_search(raw_query).only(
        'id', 'title', 'text', 'rating', 'answers_count', 'created_at',
    )[:10]

    results = []
    for item in matched:
        normalized_text = ' '.join(item.text.split())
        snippet = normalized_text if len(normalized_text) <= 110 else f'{normalized_text[:107]}...'
        results.append({
            'id': item.pk,
            'title': item.title,
            'snippet': snippet,
            'url': item.get_absolute_url(),
            'rating': item.rating,
            'answers_label': item.answers_label,
        })

    return JsonResponse({'ok': True, 'query': raw_query, 'results': results})


def secretView(request):
    return HttpResponse("<h1>Вы попали в самый секретный уголок интернета!</h1> <p><a href='/'>назад</a></p>")
