"""Wrong passwords are slowed down, and strangers cannot lock the owner out."""
import json
import multiprocessing
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from content_management.test_curator_auth import MIDDLEWARE, TEMPLATES
from dlms import login_limit

PASSWORD = 'Test-private-login!712'
PUBLIC = {'HTTP_HOST': 'manage.kuwala.space', 'HTTP_X_FORWARDED_PROTO': 'https'}


def take_many(path, count, results):
    with override_settings(OASIS_LOGIN_LIMIT_FILE=path):
        results.put(sum(login_limit.take(['account:shared']) == 0 for _ in range(count)))


class LimitCase:
    def setUp(self):
        super().setUp()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name).resolve() / 'sign-in-limits.json'
        override = override_settings(OASIS_LOGIN_LIMIT_FILE=str(self.path))
        override.enable()
        self.addCleanup(override.disable)
        self.now = 1000.0
        clock = mock.patch.object(login_limit, '_now', lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.addCleanup(login_limit._memory.clear)


class LimitStateTests(LimitCase, SimpleTestCase):
    def use_up(self, key='account:a'):
        for _ in range(5):
            self.assertEqual(login_limit.take([key]), 0)

    def test_wait_is_short_and_refused_attempts_do_not_extend_it(self):
        self.use_up()
        for _ in range(50):
            self.assertEqual(login_limit.take(['account:a']), 30)
        self.now += 29
        self.assertEqual(login_limit.take(['account:a']), 1)
        self.now += 1
        self.assertEqual(login_limit.take(['account:a']), 0)
        self.assertEqual(login_limit.take(['account:a']), 30)

    def test_wait_stays_bounded_after_a_restart_resets_the_clock(self):
        self.now = 900000.0
        self.use_up()
        self.now = 5.0
        self.assertEqual(login_limit.take(['account:a']), 30)
        self.now += 30
        self.assertEqual(login_limit.take(['account:a']), 0)

    def test_state_is_private_small_and_survives_damage(self):
        self.use_up()
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.now += 151
        self.assertEqual(login_limit.take(['account:b']), 0)
        self.assertEqual(list(json.loads(self.path.read_text())), ['account:b'])
        for damaged in ('', '{', '[]', '[' * 100000, '{"account:a": "x", "other": 1, "account:c": [NaN, 0]}'):
            with self.subTest(damaged=damaged[:20]):
                self.path.write_text(damaged)
                self.assertEqual(login_limit.take(['account:a']), 0)

    def test_unusable_state_still_limits(self):
        self.path.mkdir()
        with self.assertLogs('dlms.login_limit', 'ERROR'):
            self.use_up()
            self.assertEqual(login_limit.take(['account:a']), 30)

    def test_separate_workers_share_one_allowance(self):
        context = multiprocessing.get_context('fork')
        results = context.Queue()
        workers = [context.Process(target=take_many, args=(str(self.path), 20, results)) for _ in range(4)]
        for worker in workers:
            worker.start()
        total = sum(results.get(timeout=20) for _ in workers)
        for worker in workers:
            worker.join(timeout=20)
        self.assertEqual(total, 5)


@override_settings(ROOT_URLCONF='dlms.device_urls', MIDDLEWARE=MIDDLEWARE, TEMPLATES=TEMPLATES,
                   ALLOWED_HOSTS=['testserver', 'manage.kuwala.space'],
                   OASIS_CURATOR_ENABLED=True, OASIS_LOOPBACK_ONLY=True, OASIS_REQUIRE_CURATOR_AUTH=True,
                   OASIS_DEVICE_ADMIN_ORIGIN='', OASIS_DEVICE_ADMIN_PUBLIC_ORIGIN='https://manage.kuwala.space',
                   LOGIN_URL='/accounts/login/', LOGIN_REDIRECT_URL='/',
                   SESSION_COOKIE_NAME='oasis_curator_session', CSRF_COOKIE_NAME='oasis_curator_csrf',
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class LoginLimitTests(LimitCase, TestCase):
    def setUp(self):
        super().setUp()
        users = get_user_model().objects
        self.owner = users.create_user(username='fixture-owner', password=PASSWORD, is_staff=True)
        users.create_user(username='fixture-other', password=PASSWORD, is_staff=True)
        users.create_user(username='fixture-visitor', password=PASSWORD)

    def post(self, client, username='fixture-owner', password='wrong', headers=PUBLIC):
        client.get('/accounts/login/', **headers)
        origin = {'HTTP_ORIGIN': 'https://manage.kuwala.space'} if headers else {}
        return client.post('/accounts/login/', {'username': username, 'password': password},
                           HTTP_X_CSRFTOKEN=client.cookies[settings.CSRF_COOKIE_NAME].value, **origin, **headers)

    def client_(self):
        return APIClient(enforce_csrf_checks=True)

    def exhaust(self, username='fixture-owner', headers=PUBLIC):
        for _ in range(5):
            self.assertEqual(self.post(self.client_(), username, headers=headers).status_code, 200)
        self.assertEqual(self.post(self.client_(), username, headers=headers).status_code, 429)

    def test_guesses_wait_before_any_password_check(self):
        self.exhaust()
        with mock.patch('django.contrib.auth.forms.authenticate') as authenticate:
            response = self.post(self.client_(), password=PASSWORD)
        authenticate.assert_not_called()
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response['Retry-After'], '30')
        self.assertEqual(response['Cache-Control'], 'no-store')
        self.assertContains(response, 'Wait 30 seconds, then try again.', status_code=429)
        self.now += 30
        self.assertEqual(self.post(self.client_(), password=PASSWORD).status_code, 302)

    def test_a_known_browser_is_not_held_up_by_a_stranger(self):
        browser = self.client_()
        response = self.post(browser, password=PASSWORD)
        cookie = response.cookies[login_limit.KNOWN_BROWSER_COOKIE]
        self.assertTrue(cookie['secure'] and cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Strict')
        self.assertNotIn('fixture-owner', cookie.value)
        browser.cookies.pop(settings.SESSION_COOKIE_NAME)
        self.exhaust()
        self.assertEqual(self.post(browser, password=PASSWORD).status_code, 302)
        # Its own allowance is limited too.
        browser.cookies.pop(settings.SESSION_COOKIE_NAME)
        for _ in range(5):
            self.assertEqual(self.post(browser).status_code, 200)
        self.assertEqual(self.post(browser).status_code, 429)

    def test_known_browser_covers_one_account_and_one_password(self):
        browser = self.client_()
        self.post(browser, password=PASSWORD)
        browser.cookies.pop(settings.SESSION_COOKIE_NAME)
        self.exhaust('fixture-other')
        self.assertEqual(self.post(browser, 'fixture-other', PASSWORD).status_code, 429)
        self.exhaust()
        self.owner.set_password('Changed-private-login!934')
        self.owner.save()
        self.assertEqual(self.post(browser, password='Changed-private-login!934').status_code, 429)
        forged = self.client_()
        forged.cookies[login_limit.KNOWN_BROWSER_COOKIE] = 'forged:value:here'
        self.assertEqual(self.post(forged, password=PASSWORD).status_code, 429)

    def test_changing_the_password_keeps_the_browser_known(self):
        browser = self.client_()
        self.post(browser, password=PASSWORD)
        browser.get('/accounts/password-change/', **PUBLIC)
        changed = 'Changed-private-login!934'
        response = browser.post('/accounts/password-change/',
                                {'old_password': PASSWORD, 'new_password1': changed, 'new_password2': changed},
                                HTTP_X_CSRFTOKEN=browser.cookies[settings.CSRF_COOKIE_NAME].value,
                                HTTP_ORIGIN='https://manage.kuwala.space', **PUBLIC)
        self.assertEqual(response.status_code, 302)
        browser.cookies.pop(settings.SESSION_COOKIE_NAME)
        self.exhaust()
        self.assertEqual(self.post(browser, password=changed).status_code, 302)

    def test_public_guesses_leave_the_ssh_entrance_open(self):
        self.exhaust()
        self.assertEqual(self.post(self.client_(), password=PASSWORD, headers={}).status_code, 302)

    def test_missing_and_nonstaff_accounts_answer_the_same_way(self):
        for username in ('fixture-missing', 'fixture-visitor'):
            with self.subTest(username=username):
                self.exhaust(username)
                self.now += 200
        self.exhaust('fixture-visitor')
        self.assertEqual(self.post(self.client_(), 'fixture-visitor', PASSWORD).status_code, 429)

    def test_spelling_variants_share_an_allowance(self):
        for username in ('fixture-owner', ' fixture-owner', 'FIXTURE-OWNER', 'fixture-owner ', 'ｆixture-owner'):
            self.assertEqual(self.post(self.client_(), username).status_code, 200)
        self.assertEqual(self.post(self.client_()).status_code, 429)

    def test_many_usernames_share_the_entrance_limit(self):
        statuses = [self.post(self.client_(), 'name-%d' % index).status_code for index in range(21)]
        self.assertEqual(statuses, [200] * 20 + [429])
        self.now += 5
        self.assertEqual(self.post(self.client_(), password=PASSWORD).status_code, 302)

    def test_correct_passwords_are_not_counted(self):
        for _ in range(25):
            self.assertEqual(self.post(self.client_(), password=PASSWORD).status_code, 302)
        self.assertEqual(self.post(self.client_()).status_code, 200)
