from django.conf import settings
from django.http import Http404
from django.utils.deprecation import MiddlewareMixin


class QueryLanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.languages = {code for code, _ in settings.LANGUAGES}

    def __call__(self, request):
        language = request.GET.get("lang")
        if language in self.languages:
            cookies = request.COOKIES.copy()
            cookies[settings.LANGUAGE_COOKIE_NAME] = language
            request.COOKIES = cookies
        return self.get_response(request)


class FeatureFlagsMiddleware(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        flags = settings.CANOPY_FEATURE_FLAGS
        path = request.path_info
        route_name = getattr(request.resolver_match, "url_name", None)
        if path.startswith("/grove/") and not flags["grove"]:
            raise Http404
        if path.startswith("/market/") and not flags["marketplace"]:
            raise Http404
        if route_name == "leaderboard" and not flags["leaderboard"]:
            raise Http404
