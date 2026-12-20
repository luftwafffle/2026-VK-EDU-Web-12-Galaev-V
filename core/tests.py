from io import BytesIO
from pathlib import Path
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from questions.models import Profile


def make_image_bytes(fmt='PNG', size=(64, 64), color=(46, 139, 87)):
    buf = BytesIO()
    image = Image.new('RGB', size, color)
    image.save(buf, format=fmt)
    return buf.getvalue()


class AuthAndProfileTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=Path(self.temp_media))
        self.override.enable()

        self.password = 'StrongPass_2026!'
        self.user = User.objects.create_user(
            username='existing_user',
            email='existing@example.com',
            password=self.password,
        )
        self.profile = Profile.objects.create(user=self.user, nickname='Existing Nick')

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    # ---------- Login & Logout ----------

    def test_login_success_and_safe_next_redirect(self):
        response = self.client.post(
            reverse('login'),
            {'username': 'existing_user', 'password': self.password, 'next': '/hot/'},
        )
        self.assertRedirects(response, '/hot/')

    def test_login_blocks_open_redirect(self):
        response = self.client.post(
            reverse('login'),
            {
                'username': 'existing_user',
                'password': self.password,
                'next': 'https://evil.example.com/phish',
            },
        )
        self.assertRedirects(response, reverse('index'))

    def test_login_invalid_credentials_preserves_username_and_next(self):
        response = self.client.post(
            reverse('login'),
            {'username': 'existing_user', 'password': 'wrong', 'next': '/hot/'},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Неверный логин или пароль.')
        self.assertContains(response, 'value="existing_user"')
        self.assertContains(response, 'value="/hot/"')

    def test_logout_keeps_user_on_current_page_and_blocks_open_redirect(self):
        self.client.login(username='existing_user', password=self.password)
        response = self.client.post(reverse('logout'), {'next': '/hot/'})
        self.assertRedirects(response, '/hot/')
        self.assertFalse(response.wsgi_request.user.is_authenticated)

        self.client.login(username='existing_user', password=self.password)
        evil_resp = self.client.post(reverse('logout'), {'next': 'https://evil.example.com/'})
        self.assertRedirects(evil_resp, reverse('index'))

    # ---------- Signup ----------

    def test_signup_creates_user_and_profile_and_redirects_home(self):
        response = self.client.post(
            reverse('signup'),
            {
                'username': 'new_member',
                'email': 'new_member@example.com',
                'nickname': 'New Member',
                'password': 'UniquePassword_987!',
                'password_confirm': 'UniquePassword_987!',
            },
        )
        self.assertRedirects(response, reverse('index'))
        created_user = User.objects.get(username='new_member')
        self.assertTrue(hasattr(created_user, 'profile'))
        self.assertEqual(created_user.profile.nickname, 'New Member')

    def test_signup_validates_password_via_auth_validators(self):
        # Слишком простой / числовой пароль должен отклоняться стандартными валидаторами Django.
        response = self.client.post(
            reverse('signup'),
            {
                'username': 'weak_user',
                'email': 'weak@example.com',
                'nickname': 'Weak Nick',
                'password': '12345678',
                'password_confirm': '12345678',
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='weak_user').exists())
        self.assertContains(response, 'value="weak_user"')
        form = response.context['form']
        self.assertIn('password', form.errors)

    # ---------- Profile & Avatars ----------

    def test_profile_requires_authentication(self):
        response = self.client.get(reverse('profile'))
        self.assertRedirects(response, f"{reverse('login')}?next={reverse('profile')}")

    def test_profile_prefills_and_updates_data(self):
        self.client.login(username='existing_user', password=self.password)
        get_resp = self.client.get(reverse('profile'))
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, 'value="existing_user"')
        self.assertContains(get_resp, 'value="existing@example.com"')
        self.assertContains(get_resp, 'value="Existing Nick"')

        post_resp = self.client.post(
            reverse('profile'),
            {
                'username': 'updated_user',
                'email': 'updated@example.com',
                'nickname': 'Updated Nick',
            },
        )
        self.assertRedirects(post_resp, reverse('profile'))
        self.user.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(self.user.username, 'updated_user')
        self.assertEqual(self.user.email, 'updated@example.com')
        self.assertEqual(self.profile.nickname, 'Updated Nick')

    def test_avatar_upload_uses_media_root_and_unguessable_filename(self):
        self.client.login(username='existing_user', password=self.password)
        avatar_file = SimpleUploadedFile(
            'my_predictable_name.png',
            make_image_bytes('PNG'),
            content_type='image/png',
        )
        response = self.client.post(
            reverse('profile'),
            {
                'username': 'existing_user',
                'email': 'existing@example.com',
                'nickname': 'Existing Nick',
                'avatar': avatar_file,
            },
        )
        self.assertRedirects(response, reverse('profile'))
        self.profile.refresh_from_db()
        self.assertTrue(bool(self.profile.avatar))
        self.assertNotIn('my_predictable_name', self.profile.avatar.name)
        self.assertTrue(Path(self.profile.avatar.path).is_file())
        self.assertTrue(str(self.profile.avatar.path).startswith(self.temp_media))
        self.assertTrue(self.profile.avatar_url.startswith('/media/avatars/'))

    def test_avatar_rejects_disallowed_extension_and_oversized_file(self):
        self.client.login(username='existing_user', password=self.password)
        bmp_file = SimpleUploadedFile(
            'picture.bmp',
            make_image_bytes('BMP'),
            content_type='image/bmp',
        )
        resp_ext = self.client.post(
            reverse('profile'),
            {
                'username': 'existing_user',
                'email': 'existing@example.com',
                'nickname': 'Existing Nick',
                'avatar': bmp_file,
            },
        )
        self.assertEqual(resp_ext.status_code, 200)
        self.assertIn('avatar', resp_ext.context['form'].errors)

        with override_settings(AVATAR_MAX_SIZE=100, AVATAR_MAX_SIZE_MB=0):
            large_png = SimpleUploadedFile(
                'large.png',
                make_image_bytes('PNG', size=(128, 128)),
                content_type='image/png',
            )
            resp_size = self.client.post(
                reverse('profile'),
                {
                    'username': 'existing_user',
                    'email': 'existing@example.com',
                    'nickname': 'Existing Nick',
                    'avatar': large_png,
                },
            )
            self.assertEqual(resp_size.status_code, 200)
            self.assertIn('avatar', resp_size.context['form'].errors)

    def test_ajax_csrf_failure_returns_json_403(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.login(username='existing_user', password=self.password)
        response = csrf_client.post(
            reverse('question_vote'),
            {'question_id': 1, 'vote_type': 'like'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertFalse(response.json()['ok'])
