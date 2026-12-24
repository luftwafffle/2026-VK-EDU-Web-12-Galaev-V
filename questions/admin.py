from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User
from django.db.models import Exists, OuterRef

from .models import (
    Answer,
    AnswerLike,
    Profile,
    Question,
    QuestionLike,
    Tag,
)


# ---------- Пользователь + профиль ----------

class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    verbose_name = 'профиль'
    verbose_name_plural = 'профиль'
    fields = ('nickname', 'avatar')


admin.site.unregister(User)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    inlines = (ProfileInline,)
    list_display = ('username', 'email', 'nickname', 'is_staff', 'date_joined')
    list_select_related = ('profile',)
    list_filter = ('is_staff', 'is_superuser', 'is_active', 'date_joined')
    search_fields = ('username', 'email', 'profile__nickname')
    show_full_result_count = False

    @admin.display(description='никнейм', ordering='profile__nickname')
    def nickname(self, obj):
        profile = getattr(obj, 'profile', None)
        return profile.nickname if profile else ''


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'nickname', 'has_avatar')
    list_select_related = ('user',)
    list_filter = ('user__is_staff', 'user__date_joined')
    search_fields = ('user__username', 'nickname')
    raw_id_fields = ('user',)
    show_full_result_count = False

    @admin.display(description='аватар загружен', boolean=True)
    def has_avatar(self, obj):
        return bool(obj.avatar)


# ---------- Теги ----------

class TagUsageFilter(admin.SimpleListFilter):
    title = 'использование'
    parameter_name = 'used'

    def lookups(self, request, model_admin):
        return (('yes', 'есть вопросы'), ('no', 'нет вопросов'))

    def queryset(self, request, queryset):
        has_questions = Question.tags.through.objects.filter(tag_id=OuterRef('pk'))
        if self.value() == 'yes':
            return queryset.filter(Exists(has_questions))
        if self.value() == 'no':
            return queryset.exclude(Exists(has_questions))
        return queryset


@admin.register(Tag)
class TagAdmin(admin.ModelAdmin):
    list_display = ('id', 'name')
    list_filter = (TagUsageFilter,)
    search_fields = ('name',)
    ordering = ('name',)
    show_full_result_count = False


# ---------- Вопросы + ответы ----------

class AnswerInline(admin.TabularInline):
    model = Answer
    extra = 1
    fields = ('author', 'text', 'is_correct', 'rating', 'created_at')
    # author только для чтения: так не будет отдельного запроса на каждую строку
    # (raw_id/autocomplete-виджеты делают запрос на каждый ответ). Новым ответам
    # из админки автор проставляется в QuestionAdmin.save_formset.
    readonly_fields = ('author',)
    show_change_link = True

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('author').order_by(
            '-is_correct', '-rating', 'created_at',
        )


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ('id', 'title', 'author', 'rating', 'answers_count', 'created_at')
    list_display_links = ('id', 'title')
    list_select_related = ('author',)
    list_filter = ('created_at', 'updated_at')
    search_fields = ('title', 'author__username')
    date_hierarchy = 'created_at'
    raw_id_fields = ('author',)
    autocomplete_fields = ('tags',)
    readonly_fields = ('rating', 'answers_count', 'updated_at')
    inlines = (AnswerInline,)
    show_full_result_count = False

    def save_formset(self, request, form, formset, change):
        if formset.model is not Answer:
            return super().save_formset(request, form, formset, change)
        for answer in formset.save(commit=False):
            if not answer.author_id:
                answer.author = request.user
            answer.save()
        for answer in formset.deleted_objects:
            answer.delete()
        formset.save_m2m()
        # Пересчёт денормализованного счётчика ответов.
        question = form.instance
        Question.objects.filter(pk=question.pk).update(answers_count=question.answers.count())


@admin.register(Answer)
class AnswerAdmin(admin.ModelAdmin):
    list_display = ('id', 'short_text', 'question', 'author', 'is_correct', 'rating', 'created_at')
    list_select_related = ('question', 'author')
    list_filter = ('is_correct', 'created_at')
    search_fields = ('text', 'author__username')
    raw_id_fields = ('question', 'author')
    readonly_fields = ('rating', 'updated_at')
    show_full_result_count = False

    @admin.display(description='текст')
    def short_text(self, obj):
        return obj.short_text


# ---------- Оценки ----------

@admin.register(QuestionLike)
class QuestionLikeAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'question', 'value', 'created_at')
    list_select_related = ('user', 'question')
    list_filter = ('value', 'created_at')
    search_fields = ('user__username', 'question__title')
    raw_id_fields = ('user', 'question')
    show_full_result_count = False


@admin.register(AnswerLike)
class AnswerLikeAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'answer', 'value', 'created_at')
    list_select_related = ('user', 'answer')
    list_filter = ('value', 'created_at')
    search_fields = ('user__username',)
    raw_id_fields = ('user', 'answer')
    show_full_result_count = False
