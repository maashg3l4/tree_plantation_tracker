from django.conf import settings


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
