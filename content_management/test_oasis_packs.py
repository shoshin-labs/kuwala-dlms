"""Only normal staff sessions and CSRF may reach the fixed pack controller."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from content_management.test_curator_auth import MIDDLEWARE, TEMPLATES


@override_settings(ROOT_URLCONF='dlms.device_urls', MIDDLEWARE=MIDDLEWARE, TEMPLATES=TEMPLATES,
    ALLOWED_HOSTS=['testserver'], OASIS_CURATOR_ENABLED=True, OASIS_LOOPBACK_ONLY=True,
    OASIS_REQUIRE_CURATOR_AUTH=True, OASIS_DEVICE_ADMIN_ORIGIN='', OASIS_DEVICE_ADMIN_PUBLIC_ORIGIN='',
    LOGIN_URL='/accounts/login/', SESSION_COOKIE_NAME='oasis_curator_session', CSRF_COOKIE_NAME='oasis_curator_csrf')
class PackControlTests(TestCase):
    def setUp(self):
        self.client = APIClient(enforce_csrf_checks=True)
        get_user_model().objects.create_user(username='pack-test-staff', password='Synthetic-test-only!29', is_staff=True)

    def sign_in(self):
        token = self.client.get('/accounts/login/').cookies['oasis_curator_csrf'].value
        response = self.client.post('/accounts/login/', {'username': 'pack-test-staff', 'password': 'Synthetic-test-only!29'}, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 302)
        return self.client.get('/api/get_csrf/').json()['data']

    @patch('content_management.oasis_packs.control')
    def test_anonymous_cannot_read_or_install(self, control):
        self.assertEqual(self.client.get('/api/oasis/packs/').status_code, 401)
        self.assertIn(self.client.post('/api/oasis/packs/', {'action': 'refresh'}, format='json').status_code, (401, 403))
        control.assert_not_called()

    @patch('content_management.oasis_packs.control', return_value={'configured': True, 'packs': []})
    def test_staff_read_is_bounded_and_valid_install_uses_fixed_command(self, control):
        token = self.sign_in()
        self.assertEqual(self.client.get('/api/oasis/packs/?page=2').status_code, 200)
        control.assert_called_with({'action': 'catalogue', 'page': 2})
        body = {'action': 'install', 'pack_ids': ['malawi-farming'], 'publication_sha256': 'a' * 64, 'request_id': 'install-fixture'}
        response = self.client.post('/api/oasis/packs/', body, format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200, response.content)
        control.assert_called_with(body)

    @patch('content_management.oasis_packs.control', return_value={'configured': True, 'bundles': []})
    def test_removal_and_kiwix_commands_pass_with_their_exact_fields_only(self, control):
        token = self.sign_in()
        self.assertEqual(self.client.get('/api/oasis/packs/?lane=files&page=2').status_code, 200)
        control.assert_called_with({'action': 'files-status', 'page': 2})
        self.assertEqual(self.client.get('/api/oasis/packs/?lane=other').status_code, 400)
        common = {'publication_sha256': 'a' * 64, 'request_id': 'fixture'}
        for body in ({'action': 'install', 'pack_ids': [], 'remove_pack_ids': ['water'], **common}, {'action': 'files-refresh'},
                {'action': 'files-install', 'bundle_ids': ['water'], **common}, {'action': 'files-remove', 'bundle_ids': ['water'], **common},
                {'action': 'files-rollback', 'job_id': 'b' * 32, 'request_id': 'fixture'}):
            self.assertEqual(self.client.post('/api/oasis/packs/', body, format='json', HTTP_X_CSRFTOKEN=token).status_code, 200, body)
            control.assert_called_with(body)
        control.reset_mock()
        for body in ({'action': 'files-install', 'pack_ids': ['water'], **common}, {'action': 'refresh', 'request_id': 'x'}, {'action': ['refresh']}):
            self.assertEqual(self.client.post('/api/oasis/packs/', body, format='json', HTTP_X_CSRFTOKEN=token).status_code, 400, body)
        control.assert_not_called()

    def test_the_installer_reason_code_reaches_the_page_and_other_text_does_not(self):
        import json, os, socket, tempfile, threading
        from unittest.mock import Mock
        from content_management import oasis_packs as module
        def answer(value):
            path = os.path.join(tempfile.mkdtemp(), 's')
            server = socket.socket(socket.AF_UNIX); server.bind(path); server.listen(1)
            def serve():
                connection, _ = server.accept(); connection.recv(4096)
                connection.sendall(json.dumps(value).encode() + b'\n'); connection.close(); server.close()
            threading.Thread(target=serve, daemon=True).start()
            me, real = os.getuid(), os.lstat
            def lstat(target):
                info = real(target)
                return Mock(st_mode=(info.st_mode & ~0o777) | (0o660 if target == path else 0o755), st_uid=me if target == path else 0)
            with patch.object(module, 'SOCKET', path), patch.object(module.os, 'lstat', lstat), \
                    patch.object(module.pwd, 'getpwnam', return_value=Mock(pw_uid=me)):
                return module.control({'action': 'refresh'})
        self.assertEqual(answer({'success': True, 'data': {'packs': []}}), {'packs': []})
        with self.assertRaisesMessage(ValueError, 'pack:access_refused'): answer({'success': False, 'reason': 'access_refused', 'error': 'x'})
        with self.assertRaisesMessage(ValueError, 'Existing books remain available'): answer({'success': False, 'reason': '/private/path', 'error': 'x'})

    @patch('content_management.oasis_packs.control')
    def test_csrf_and_cross_origin_write_rejected_before_socket(self, control):
        token = self.sign_in()
        control.reset_mock()
        self.assertEqual(self.client.post('/api/oasis/packs/', {'action': 'refresh'}, format='json').status_code, 403)
        self.assertEqual(self.client.post('/api/oasis/packs/', {'action': 'refresh'}, format='json',
            HTTP_X_CSRFTOKEN=token, HTTP_ORIGIN='https://outside.example').status_code, 403)
        control.assert_not_called()

    @patch('content_management.oasis_packs.control')
    def test_arbitrary_paths_urls_shells_and_unbounded_catalogue_pages_are_refused(self, control):
        token = self.sign_in()
        control.reset_mock()
        for body in ({'action': 'refresh', 'url': 'https://outside.example'}, {'action': 'install', 'path': '/tmp'}, {'action': 'exec', 'command': 'id'}):
            self.assertEqual(self.client.post('/api/oasis/packs/', body, format='json', HTTP_X_CSRFTOKEN=token).status_code, 400)
        self.assertEqual(self.client.get('/api/oasis/packs/?page=99').status_code, 400)
        self.assertEqual(self.client.get('/api/oasis/packs/?path=/tmp').status_code, 400)
        control.assert_not_called()

    @patch('content_management.oasis_packs.control', side_effect=ValueError('Fixed local service unavailable'))
    def test_unavailable_installer_is_explicit_and_does_not_report_an_install(self, control):
        token = self.sign_in()
        response = self.client.get('/api/oasis/packs/')
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['data']['configured'])
        response = self.client.post('/api/oasis/packs/', {'action': 'refresh'}, format='json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 409)
        self.assertFalse(response.json()['success'])
