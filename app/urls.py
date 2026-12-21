from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve

from questions import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('core.urls')),
    path('', views.index, name='index'),
    path('hot/', views.hot, name='hot'),
    path('tag/<str:tag_name>/', views.tag_questions, name='tag'),
    path('question/<int:question_id>/', views.question_details, name='question_details'),
    path('ask/', views.ask, name='ask'),
    path('api/questions/search/', views.search_questions, name='question_search'),
    path('api/questions/vote/', views.question_vote, name='question_vote'),
    path('api/answers/vote/', views.answer_vote, name='answer_vote'),
    path('api/answers/correct/', views.mark_correct_answer, name='mark_correct_answer'),
    path('secret/', views.secretView, name='secret'),
]

if settings.DEBUG or settings.SERVE_STATIC:
    urlpatterns += [
        re_path(r'^static/(?P<path>.*)$', serve, {'document_root': settings.STATIC_ROOT}),
        re_path(r'^uploads/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]

if settings.DEBUG and 'debug_toolbar' in settings.INSTALLED_APPS:
    urlpatterns.append(path('__debug__/', include('debug_toolbar.urls')))
