from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib.auth import authenticate, password_validation
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction

from questions.context_processors import SIDEBAR_CACHE_KEY
from questions.models import Profile

ALLOWED_IMAGE_FORMATS = {'JPEG', 'PNG', 'GIF', 'WEBP'}


class StyledFormMixin:
    """Добавляет CSS-класс is-invalid полям, содержащим ошибки валидации."""

    def _mark_invalid_fields(self):
        for field_name in self.errors:
            if field_name in self.fields:
                widget = self.fields[field_name].widget
                existing = widget.attrs.get('class', '')
                classes = existing.split()
                if 'is-invalid' not in classes:
                    classes.append('is-invalid')
                widget.attrs['class'] = ' '.join(classes)

    def full_clean(self):
        super().full_clean()
        if self.is_bound:
            self._mark_invalid_fields()


def validate_avatar_file(avatar):
    """Проверка расширения, формата и максимального размера загружаемой аватарки."""
    if not avatar or not isinstance(avatar, UploadedFile):
        return avatar

    ext = Path(avatar.name).suffix.lower().lstrip('.')
    allowed_exts = tuple(e.lower() for e in settings.AVATAR_ALLOWED_EXTENSIONS)
    if ext not in allowed_exts:
        allowed_label = ', '.join(e.upper() for e in allowed_exts)
        raise forms.ValidationError(
            f'Недопустимое расширение файла. Разрешённые форматы: {allowed_label}.'
        )

    pil_image = getattr(avatar, 'image', None)
    if pil_image is not None and pil_image.format not in ALLOWED_IMAGE_FORMATS:
        allowed_label = ', '.join(e.upper() for e in allowed_exts)
        raise forms.ValidationError(
            f'Неподдерживаемый формат изображения. Разрешены: {allowed_label}.'
        )

    if avatar.size > settings.AVATAR_MAX_SIZE:
        raise forms.ValidationError(
            f'Размер файла не должен превышать {settings.AVATAR_MAX_SIZE_MB} МБ.'
        )

    return avatar


class LoginForm(StyledFormMixin, forms.Form):
    username = forms.CharField(
        label='Login',
        max_length=150,
        widget=forms.TextInput(attrs={
            'id': 'login-input',
            'placeholder': 'Введите логин',
            'autocomplete': 'username',
        }),
    )
    password = forms.CharField(
        label='Password',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'id': 'pass-input',
            'placeholder': 'Введите пароль',
            'autocomplete': 'current-password',
        }),
    )

    def __init__(self, *args, request=None, **kwargs):
        self.request = request
        self.user = None
        super().__init__(*args, **kwargs)

    def clean_username(self):
        return self.cleaned_data['username'].strip()

    def clean(self):
        cleaned_data = super().clean()
        username = cleaned_data.get('username')
        password = cleaned_data.get('password')

        if username and password:
            user = authenticate(self.request, username=username, password=password)
            if user is None:
                raise forms.ValidationError('Неверный логин или пароль.')
            if not user.is_active:
                raise forms.ValidationError('Учётная запись отключена.')
            self.user = user
        return cleaned_data


class SignupForm(StyledFormMixin, forms.ModelForm):
    username = forms.CharField(
        label='Login',
        max_length=150,
        widget=forms.TextInput(attrs={
            'id': 'signup-login-input',
            'placeholder': 'cool_monkey_228',
            'autocomplete': 'username',
        }),
    )
    email = forms.EmailField(
        label='Email',
        required=True,
        max_length=254,
        widget=forms.EmailInput(attrs={
            'id': 'signup-email-input',
            'placeholder': 'example@mail.ru',
            'autocomplete': 'email',
        }),
    )
    nickname = forms.CharField(
        label='NickName',
        required=True,
        max_length=64,
        widget=forms.TextInput(attrs={
            'id': 'signup-nick-input',
            'placeholder': 'Ваше отображаемое имя',
        }),
    )
    password = forms.CharField(
        label='Password',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'id': 'signup-pass-input',
            'placeholder': 'Введите пароль',
            'autocomplete': 'new-password',
        }),
    )
    password_confirm = forms.CharField(
        label='Repeat password',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'id': 'signup-pass-confirm-input',
            'placeholder': 'Повторите пароль',
            'autocomplete': 'new-password',
        }),
    )
    avatar = forms.ImageField(
        label='Upload avatar',
        required=False,
        widget=forms.FileInput(attrs={
            'id': 'avatar-input',
            'accept': '.jpg,.jpeg,.png,.gif,.webp,image/*',
        }),
    )

    class Meta:
        model = User
        fields = ('username', 'email')

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('Пользователь с таким логином уже существует.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Пользователь с таким email уже зарегистрирован.')
        return email

    def clean_nickname(self):
        nickname = self.cleaned_data['nickname'].strip()
        if not nickname:
            raise forms.ValidationError('Укажите отображаемое имя (никнейм).')
        return nickname

    def clean_avatar(self):
        return validate_avatar_file(self.cleaned_data.get('avatar'))

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        password_confirm = cleaned_data.get('password_confirm')

        if password and password_confirm and password != password_confirm:
            self.add_error('password_confirm', 'Пароли не совпадают.')

        if password:
            candidate_user = User(
                username=cleaned_data.get('username') or '',
                email=cleaned_data.get('email') or '',
                first_name=cleaned_data.get('nickname') or '',
            )
            try:
                password_validation.validate_password(password, user=candidate_user)
            except DjangoValidationError as exc:
                self.add_error('password', exc)

        return cleaned_data

    def save(self, commit=True):
        with transaction.atomic():
            user = super().save(commit=False)
            user.email = self.cleaned_data['email']
            user.set_password(self.cleaned_data['password'])
            if commit:
                user.save()
                Profile.objects.create(
                    user=user,
                    nickname=self.cleaned_data['nickname'],
                    avatar=self.cleaned_data.get('avatar') or None,
                )
                cache.delete(SIDEBAR_CACHE_KEY)
            return user


class ProfileForm(StyledFormMixin, forms.ModelForm):
    username = forms.CharField(
        label='Login',
        max_length=150,
        widget=forms.TextInput(attrs={
            'id': 'login-input',
            'autocomplete': 'username',
        }),
    )
    email = forms.EmailField(
        label='Email',
        required=True,
        max_length=254,
        widget=forms.EmailInput(attrs={
            'id': 'email-input',
            'autocomplete': 'email',
        }),
    )
    nickname = forms.CharField(
        label='NickName',
        required=True,
        max_length=64,
        widget=forms.TextInput(attrs={
            'id': 'nick-input',
        }),
    )
    avatar = forms.ImageField(
        label='Upload avatar',
        required=False,
        widget=forms.FileInput(attrs={
            'id': 'avatar-input',
            'accept': '.jpg,.jpeg,.png,.gif,.webp,image/*',
        }),
    )

    class Meta:
        model = User
        fields = ('username', 'email')

    def __init__(self, *args, **kwargs):
        instance = kwargs.get('instance')
        initial = dict(kwargs.get('initial') or {})
        if instance and instance.pk:
            profile = getattr(instance, 'profile', None)
            initial.setdefault('nickname', (profile.nickname if profile and profile.nickname else instance.username))
        kwargs['initial'] = initial
        super().__init__(*args, **kwargs)

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        qs = User.objects.filter(username__iexact=username)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('Этот логин уже занят другим пользователем.')
        return username

    def clean_email(self):
        email = self.cleaned_data['email'].strip()
        qs = User.objects.filter(email__iexact=email)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('Этот email уже используется другим пользователем.')
        return email

    def clean_nickname(self):
        nickname = self.cleaned_data['nickname'].strip()
        if not nickname:
            raise forms.ValidationError('Укажите отображаемое имя (никнейм).')
        return nickname

    def clean_avatar(self):
        return validate_avatar_file(self.cleaned_data.get('avatar'))

    def save(self, commit=True):
        with transaction.atomic():
            user = super().save(commit=False)
            user.email = self.cleaned_data['email']
            if commit:
                user.save()
                profile, _ = Profile.objects.get_or_create(user=user)
                profile.nickname = self.cleaned_data['nickname']
                uploaded_avatar = self.cleaned_data.get('avatar')
                if isinstance(uploaded_avatar, UploadedFile):
                    profile.avatar = uploaded_avatar
                profile.save()
                cache.delete(SIDEBAR_CACHE_KEY)
            return user
