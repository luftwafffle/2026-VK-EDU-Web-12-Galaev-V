from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render

from .models import Answer, Question, Tag
from .utils import paginate

# Вьюшки «тонкие»: выборки — в менеджерах моделей, пагинация — в utils,
# логика отображения (url, подписи, аватар) — в методах моделей.


def index(request):
    page_obj = paginate(Question.objects.new(), request)
    return render(request, 'questions/index.html', {'page_obj': page_obj})


def hot(request):
    page_obj = paginate(Question.objects.best(), request)
    return render(request, 'questions/hot-questions.html', {'page_obj': page_obj})


def tag_questions(request, tag_name):
    tag = get_object_or_404(Tag, name=tag_name)
    page_obj = paginate(Question.objects.by_tag(tag), request)
    return render(request, 'questions/tag.html', {'tag': tag, 'page_obj': page_obj})


def question_details(request, question_id):
    question = get_object_or_404(Question.objects.with_related(), pk=question_id)
    page_obj = paginate(Answer.objects.for_question(question), request, per_page=10)
    return render(request, 'questions/question_details.html', {'question': question, 'page_obj': page_obj})


def login(request):
    return render(request, 'questions/login.html')


def register(request):
    return render(request, 'questions/register.html')


def settings(request):
    return render(request, 'questions/settings.html')


def ask(request):
    return render(request, 'questions/ask.html')


def secretView(request):
    return HttpResponse('<h1>Вы попали в самый секретный уголок интернета!</h1> <p><a href=\'/\'>назад</a></p>')
