"""Standard Django staff sessions for the private device curator."""
import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.views import LoginView, LogoutView, PasswordChangeView, PasswordChangeDoneView, redirect_to_login
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.urls import reverse_lazy
from django.views.decorators.http import require_safe
from django.views.generic import TemplateView

from dlms import login_limit
from dlms.preview_middleware import PrivatePreviewMiddleware, is_loopback_request


@lru_cache(maxsize=1)
def curator_ui():
    # Separate server resources keep the login usable without JavaScript and
    # permit later translations without introducing a second frontend bundle.
    return json.loads((Path(__file__).parent / 'locales/curator.en.json').read_text(encoding='utf-8'))


class CuratorProxyOriginMiddleware:
    """Trust configured HTTPS hosts only from a direct loopback proxy peer."""
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        hosts = {urlsplit(origin).netloc for origin in (
            getattr(settings, 'OASIS_DEVICE_ADMIN_ORIGIN', ''),
            getattr(settings, 'OASIS_DEVICE_ADMIN_PUBLIC_ORIGIN', ''),
        ) if origin}
        protocol = request.META.get('HTTP_X_FORWARDED_PROTO')
        trusted = False
        if protocol is not None:
            if (not hosts or not is_loopback_request(request) or protocol != 'https'
                    or request.get_host() not in hosts):
                return PrivatePreviewMiddleware.denied(curator_ui()['invalid_proxy_origin'])
            request.META['wsgi.url_scheme'] = 'https'
            trusted = True
        elif hosts and request.get_host() in hosts:
            return PrivatePreviewMiddleware.denied(curator_ui()['invalid_proxy_origin'])
        response = self.get_response(request)
        if trusted:
            # The SSH-forwarded localhost origin remains usable over local
            # HTTP; every cookie emitted on the configured HTTPS origin is Secure.
            for name in (settings.SESSION_COOKIE_NAME, settings.CSRF_COOKIE_NAME):
                if name in response.cookies:
                    response.cookies[name]['secure'] = True
        return response


class CuratorSessionMiddleware:
    """Guard the complete device application, including upstream legacy read endpoints."""
    PUBLIC_VIEWS = frozenset(('oasis-login', 'oasis-health', 'oasis-prefix-root'))
    NAVIGATION_VIEWS = frozenset(('oasis-home', 'oasis-password-change', 'oasis-password-change-done'))

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if getattr(settings, 'OASIS_REQUIRE_CURATOR_AUTH', False):
            response['Cache-Control'] = 'no-store'
        return response

    def process_view(self, request, view_func, view_args, view_kwargs):
        if not getattr(settings, 'OASIS_REQUIRE_CURATOR_AUTH', False):
            return None
        if request.resolver_match.url_name in self.PUBLIC_VIEWS:
            return None
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated and user.is_active and user.is_staff:
            navigation = (request.method == 'GET' and request.resolver_match.url_name in self.NAVIGATION_VIEWS
                          and request.META.get('HTTP_SEC_FETCH_MODE') == 'navigate'
                          and request.META.get('HTTP_SEC_FETCH_DEST') == 'document')
            if not navigation and not PrivatePreviewMiddleware.browser_origin_allowed(request):
                return PrivatePreviewMiddleware.denied(curator_ui()['invalid_browser_origin'])
            return None
        application_path = request.path_info
        prefix = getattr(settings, 'OASIS_DEVICE_BASE_PATH', '')
        if prefix and application_path.startswith(prefix + '/'):
            application_path = application_path[len(prefix):]
        if application_path.startswith(('/api/', '/media/', '/builds/')):
            return JsonResponse({'success': False, 'data': None, 'error': curator_ui()['session_required']},
                                status=403 if user is not None and user.is_authenticated else 401,
                                headers={'Cache-Control': 'no-store'})
        if user is not None and user.is_authenticated:
            return PrivatePreviewMiddleware.denied(curator_ui()['staff_required'])
        return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)


class CuratorContext:
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['curator_ui'] = curator_ui()
        return context


class CuratorAuthenticationForm(AdminAuthenticationForm):
    """Check the sign-in limit before doing any password work."""
    retry_after = 0

    def clean(self):
        username = self.cleaned_data.get('username')
        if username is None or not self.cleaned_data.get('password'):
            return super().clean()
        keys = login_limit.attempt_keys(self.request, username)
        # Taken before checking, so simultaneous guesses cannot share an attempt.
        self.retry_after = login_limit.take(keys)
        if self.retry_after:
            raise ValidationError(curator_ui()['too_many_attempts'].format(seconds=self.retry_after),
                                  code='too_many_attempts')
        cleaned = super().clean()
        login_limit.give_back(keys)
        return cleaned


class CuratorLoginView(CuratorContext, LoginView):
    template_name = 'curator/login.html'
    authentication_form = CuratorAuthenticationForm

    def form_valid(self, form):
        response = super().form_valid(form)
        login_limit.remember_browser(self.request, response, form.get_user())
        return response

    def form_invalid(self, form):
        response = super().form_invalid(form)
        if form.retry_after:
            response.status_code = 429
            response['Retry-After'] = str(form.retry_after)
        return response

    def get_success_url(self):
        target = super().get_success_url()
        prefix = getattr(settings, 'OASIS_DEVICE_BASE_PATH', '')
        if prefix:
            parsed = urlsplit(target)
            decoded_path = unquote(parsed.path)
            if (parsed.scheme or parsed.netloc or not decoded_path.startswith(prefix + '/')
                    or '\\' in decoded_path or any(part in ('.', '..') for part in decoded_path.split('/'))):
                return settings.LOGIN_REDIRECT_URL
        return target


class CuratorLogoutView(LogoutView):
    next_page = 'oasis-login'


class CuratorPasswordChangeView(CuratorContext, PasswordChangeView):
    template_name = 'curator/password_change.html'
    success_url = reverse_lazy('oasis-password-change-done')

    def form_valid(self, form):
        response = super().form_valid(form)
        login_limit.remember_browser(self.request, response, form.user)
        return response


class CuratorPasswordChangeDoneView(CuratorContext, PasswordChangeDoneView):
    template_name = 'curator/password_change_done.html'


class CuratorShellView(CuratorContext, TemplateView):
    template_name = 'index.html'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context['curator_session'] = bool(user.is_authenticated and user.is_active and user.is_staff)
        return context


@require_safe
def health(request):
    """Minimal loopback readiness, with no catalogue, operator or job information."""
    return JsonResponse({'success': True, 'data': {'ready': True, 'authentication_required': True}, 'error': None},
                        headers={'Cache-Control': 'no-store'})
