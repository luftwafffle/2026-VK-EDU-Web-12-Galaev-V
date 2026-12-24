from django.contrib import messages
from django.contrib.auth import login as auth_login, logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render, resolve_url
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.csrf import csrf_failure as django_csrf_failure
from django.views.decorators.http import require_POST

from questions.models import Profile

from .forms import LoginForm, ProfileForm, SignupForm


def get_safe_redirect_url(request, fallback='index', allow_referer=False):
    """Возвращает проверенный URL редиректа (защита от open redirect)."""
    candidates = [
        request.POST.get('next'),
        request.GET.get('next'),
    ]
    if allow_referer:
        candidates.append(request.META.get('HTTP_REFERER'))

    allowed_hosts = {request.get_host()}
    require_https = request.is_secure()
    for candidate in candidates:
        if candidate and url_has_allowed_host_and_scheme(
            url=candidate,
            allowed_hosts=allowed_hosts,
            require_https=require_https,
        ):
            return candidate
    return resolve_url(fallback)


def login_view(request):
    next_param = request.POST.get('next') or request.GET.get('next') or ''
    if request.method == 'POST':
        form = LoginForm(request.POST, request=request)
        if form.is_valid():
            auth_login(request, form.user)
            return redirect(get_safe_redirect_url(request, fallback='index'))
    else:
        form = LoginForm(request=request)

    return render(request, 'core/login.html', {'form': form, 'next': next_param})


@require_POST
def logout_view(request):
    auth_logout(request)
    return redirect(get_safe_redirect_url(request, fallback='index', allow_referer=True))


def signup_view(request):
    if request.method == 'POST':
        form = SignupForm(request.POST, request.FILES)
        if form.is_valid():
            user = form.save()
            auth_login(request, user)
            return redirect('index')
    else:
        form = SignupForm()

    return render(request, 'core/signup.html', {'form': form})


@login_required
def profile_view(request):
    profile, _ = Profile.objects.get_or_create(user=request.user)
    if request.method == 'POST':
        form = ProfileForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, 'Настройки профиля сохранены.')
            return redirect('profile')
    else:
        form = ProfileForm(instance=request.user)

    return render(request, 'core/profile.html', {'form': form, 'profile': profile})


def csrf_failure(request, reason=''):
    """Для AJAX-запросов возвращаем JSON 403 вместо HTML-страницы ошибки CSRF."""
    is_ajax = (
        request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or 'application/json' in request.headers.get('Accept', '')
        or request.path.startswith('/api/')
    )
    if is_ajax:
        return JsonResponse(
            {
                'ok': False,
                'error': 'Ошибка проверки CSRF-токена. Обновите страницу и попробуйте снова.',
            },
            status=403,
        )
    return django_csrf_failure(request, reason=reason)
