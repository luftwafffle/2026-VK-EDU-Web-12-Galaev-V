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
        self.assertTrue(self.profile.avatar_url.startswith('/uploads/avatars/'))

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


class SimpleWsgiAndServerConfigTests(TestCase):
    def _call_wsgi(self, method='GET', query_string='', body=b'', content_type=''):
        import simple_wsgi

        captured = {}

        def start_response(status, headers):
            captured['status'] = status
            captured['headers'] = dict(headers)

        environ = {
            'REQUEST_METHOD': method,
            'PATH_INFO': '/',
            'QUERY_STRING': query_string,
            'CONTENT_LENGTH': str(len(body)),
            'CONTENT_TYPE': content_type,
            'wsgi.input': BytesIO(body),
        }
        chunks = simple_wsgi.application(environ, start_response)
        text = b''.join(chunks).decode('utf-8')
        return captured['status'], captured['headers'], text

    def test_simple_wsgi_displays_get_and_post_urlencoded_params_and_escapes_html(self):
        body = 'user=pupkin&role=student&xss=%3Cscript%3Ealert(1)%3C%2Fscript%3E'.encode('utf-8')
        status, headers, html_text = self._call_wsgi(
            method='POST',
            query_string='tag=django&tag=nginx&page=2',
            body=body,
            content_type='application/x-www-form-urlencoded',
        )
        self.assertEqual(status, '200 OK')
        self.assertIn('text/html', headers['Content-Type'])
        self.assertIn('<code>tag</code> = <code>django</code>', html_text)
        self.assertIn('<code>tag</code> = <code>nginx</code>', html_text)
        self.assertIn('<code>page</code> = <code>2</code>', html_text)
        self.assertIn('<code>user</code> = <code>pupkin</code>', html_text)
        self.assertIn('<code>role</code> = <code>student</code>', html_text)
        self.assertNotIn('<script>alert(1)</script>', html_text)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html_text)

    def test_simple_wsgi_handles_multipart_and_empty_requests(self):
        status_empty, _, empty_html = self._call_wsgi(method='GET')
        self.assertEqual(status_empty, '200 OK')
        self.assertEqual(empty_html.count('(нет параметров)'), 2)

        boundary = '----WebKitFormBoundary7MA4YWxkTrZu0gW'
        multipart_body = (
            f'--{boundary}\r\n'
            'Content-Disposition: form-data; name="title"\r\n\r\n'
            'Привет WSGI\r\n'
            f'--{boundary}\r\n'
            'Content-Disposition: form-data; name="avatar"; filename="pic.jpg"\r\n'
            'Content-Type: image/jpeg\r\n\r\n'
            'JPEGDATA\r\n'
            f'--{boundary}--\r\n'
        ).encode('utf-8')
        status_mp, _, mp_html = self._call_wsgi(
            method='POST',
            body=multipart_body,
            content_type=f'multipart/form-data; boundary={boundary}',
        )
        self.assertEqual(status_mp, '200 OK')
        self.assertIn('<code>title</code> = <code>Привет WSGI</code>', mp_html)
        self.assertIn('<code>avatar</code> = <code>&lt;file: pic.jpg, 8 bytes&gt;</code>', mp_html)

    def test_gunicorn_and_nginx_configs_match_hw6_requirements(self):
        base_dir = Path(__file__).resolve().parent.parent

        gunicorn_ns = {}
        exec((base_dir / 'gunicorn.conf.py').read_text(encoding='utf-8'), gunicorn_ns)
        self.assertEqual(gunicorn_ns['workers'], 2)
        self.assertEqual(gunicorn_ns['wsgi_app'], 'app.wsgi:application')

        simple_ns = {}
        exec((base_dir / 'gunicorn_simple.conf.py').read_text(encoding='utf-8'), simple_ns)
        self.assertIn('8081', simple_ns['bind'])
        self.assertEqual(simple_ns['wsgi_app'], 'simple_wsgi:application')

        nginx_conf_path = base_dir / 'nginx' / 'quoi.conf'
        nginx_lines = nginx_conf_path.read_text(encoding='utf-8').splitlines()
        self.assertLessEqual(len(nginx_lines), 50, 'Конфиг nginx не должен превышать 50 строк')
        nginx_text = '\n'.join(nginx_lines)
        self.assertIn('location ^~ /uploads/', nginx_text)
        self.assertIn('upstream ', nginx_text)
        self.assertIn('proxy_cache ', nginx_text)
        self.assertIn('gzip on;', nginx_text)
        self.assertIn('expires ', nginx_text)
