"""Slow down password guessing without letting a stranger lock the owner out.

Every request reaches the manager from a loopback proxy, so there is no client
address to count by. Wrong passwords are counted by username and by entrance
(SSH, Tailscale or the public hostname) instead. An empty allowance refills
steadily: refused attempts never lengthen the wait. A browser that has already
signed in to an account has its own allowance, which nobody else can use up.
"""
import fcntl
import hashlib
import json
import logging
import math
import os
import secrets
import stat
import threading
import time
import unicodedata
from contextlib import contextmanager

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.utils.crypto import constant_time_compare

logger = logging.getLogger(__name__)

KNOWN_BROWSER_COOKIE = 'oasis_curator_known_browser'
KNOWN_BROWSER_AGE = 180 * 24 * 60 * 60
KNOWN_BROWSER_SALT = 'dlms.login_limit.known_browser'

# (attempts available at once, seconds until one more is available)
ACCOUNT_LIMIT = (5, 30)
BROWSER_LIMIT = (5, 30)
# Bounds the total password hashing work strangers can cause at one entrance.
ENTRANCE_LIMIT = (20, 5)
LIMITS = {'account': ACCOUNT_LIMIT, 'browser': BROWSER_LIMIT, 'entrance': ENTRANCE_LIMIT}
MAX_STATE_BYTES = 256 * 1024

_memory = {}
_memory_lock = threading.Lock()


def _now():
    # Shared by every process on the machine and unaffected by clock changes.
    # It restarts at boot, which take() allows for.
    return time.monotonic()


def _available(state, key, now):
    capacity, interval = LIMITS[key.split(':', 1)[0]]
    try:
        tokens, updated = state[key]
        tokens, updated = float(tokens), float(updated)
        if not (math.isfinite(tokens) and math.isfinite(updated)):
            raise ValueError
    except (KeyError, TypeError, ValueError):
        return float(capacity)
    elapsed = max(0.0, now - updated)
    return min(float(capacity), max(0.0, tokens) + elapsed / interval)


@contextmanager
def _file_state(path):
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(descriptor, 'r+b') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise OSError('Sign-in limit state must be a regular file.')
        # Released when the file closes, including if the worker is killed.
        fcntl.flock(stream, fcntl.LOCK_EX)
        try:
            state = json.loads(stream.read(MAX_STATE_BYTES))
        except (ValueError, RecursionError):
            state = {}
        if not isinstance(state, dict):
            state = {}
        yield state
        stream.seek(0)
        stream.write(json.dumps(state).encode())
        stream.truncate()


def _update(change):
    """Apply one change to the state shared by all workers, and return its result."""
    path = getattr(settings, 'OASIS_LOGIN_LIMIT_FILE', '')
    if path:
        try:
            with _file_state(path) as state:
                return change(state)
        except OSError:
            # Keep limiting within this worker rather than refusing every
            # sign-in or allowing unlimited guesses.
            logger.exception('Sign-in limit state is unavailable; counting in this worker only.')
    with _memory_lock:
        return change(_memory)


def take(keys):
    """Use one attempt from every key, or return the seconds to wait using none."""
    def change(state):
        now = _now()
        for key in list(state):
            # A full allowance is the same as no record, so the state stays small.
            if key.split(':', 1)[0] not in LIMITS or _available(state, key, now) >= LIMITS[key.split(':', 1)[0]][0]:
                del state[key]
            elif state[key][1] > now:
                # Recorded before a reboot. Refill from now, not from whenever
                # the new uptime passes the old one, which could take weeks.
                state[key] = [state[key][0], now]
        available = {key: _available(state, key, now) for key in keys}
        wait = max((1 - tokens) * LIMITS[key.split(':', 1)[0]][1] for key, tokens in available.items())
        if wait > 0:
            return max(1, math.ceil(wait))
        for key, tokens in available.items():
            state[key] = [tokens - 1, now]
        return 0
    return _update(change)


def give_back(keys):
    """A correct password does not count towards the limit."""
    def change(state):
        now = _now()
        for key in keys:
            capacity = LIMITS[key.split(':', 1)[0]][0]
            state[key] = [min(capacity, _available(state, key, now) + 1), now]
    _update(change)


def _known_browser(request, username):
    """Return this browser's identifier if it has signed in to this account before."""
    try:
        value = signing.loads(request.COOKIES[KNOWN_BROWSER_COOKIE], salt=KNOWN_BROWSER_SALT, max_age=KNOWN_BROWSER_AGE)
        user = get_user_model()._default_manager.get(pk=value['user'])
        if (user.is_active and user.is_staff and _normalise(user.get_username()) == username
                and constant_time_compare(value['password'], user.get_session_auth_hash())):
            return str(value['browser'])
    except (KeyError, TypeError, ValueError, signing.BadSignature, get_user_model().DoesNotExist):
        pass
    return None


def remember_browser(request, response, user):
    """Give this browser its own allowance until the account's password changes."""
    browser = _known_browser(request, _normalise(user.get_username())) or secrets.token_hex(16)
    response.set_cookie(
        KNOWN_BROWSER_COOKIE,
        signing.dumps({'user': user.pk, 'password': user.get_session_auth_hash(), 'browser': browser},
                      salt=KNOWN_BROWSER_SALT),
        max_age=KNOWN_BROWSER_AGE, path=settings.SESSION_COOKIE_PATH, secure=request.is_secure(),
        httponly=True, samesite='Strict')


def _normalise(username):
    return unicodedata.normalize('NFKC', str(username).strip()).casefold()


def _digest(*values):
    # No usernames are kept in the state file.
    return hashlib.sha256('\0'.join(values).encode('utf-8', 'surrogatepass')).hexdigest()


def attempt_keys(request, username):
    username = _normalise(username)
    browser = _known_browser(request, username)
    if browser:
        return ['browser:' + _digest(browser)]
    # CuratorProxyOriginMiddleware accepts HTTPS only for configured hostnames,
    # so a sender cannot invent entrances to gain extra attempts.
    entrance = request.get_host().lower() if request.is_secure() else 'local'
    return ['account:' + _digest(entrance, username), 'entrance:' + _digest(entrance)]
