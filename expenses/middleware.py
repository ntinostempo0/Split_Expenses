import re

from django.conf import settings
from django.contrib.auth.views import redirect_to_login


class LoginRequiredMiddleware:
    """
    Blocks every request from an unauthenticated user, except for the
    small set of URLs listed in settings.LOGIN_EXEMPT_URLS (login page,
    admin site, static files).

    This is a deliberate, blanket restriction: since there is no public
    signup, the whole app is meant to be private to invited friends only.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.exempt_urls = [re.compile(url) for url in getattr(settings, 'LOGIN_EXEMPT_URLS', [])]

    def __call__(self, request):
        if not request.user.is_authenticated:
            path = request.path_info.lstrip('/')
            if not any(pattern.match(path) for pattern in self.exempt_urls):
                return redirect_to_login(request.get_full_path())
        elif not request.user.is_active:
            # Extra safety net: a deactivated account is logged out immediately.
            from django.contrib.auth import logout
            logout(request)
            return redirect_to_login(request.get_full_path())

        return self.get_response(request)
