import json
from urllib.parse import urlencode

from django.conf import settings
from django.templatetags.static import static
from django.utils.safestring import mark_safe
from django.utils.translation import gettext


def _absolute_url(path):
    if path.startswith(("https://", "http://")):
        return path
    return f"{settings.CANOPY_SITE_URL.rstrip('/')}/{path.lstrip('/')}"


def _json_ld_script(value):
    if value is None:
        return None
    serialized = json.dumps(value, ensure_ascii=False)
    serialized = serialized.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    return mark_safe(serialized)


def build_seo(
    request,
    *,
    title,
    description,
    image=None,
    card_type="website",
    indexable=True,
    structured_data=None,
    path=None,
    image_alt=None,
    title_args=None,
):
    language = getattr(request, "LANGUAGE_CODE", "en").split("-")[0]
    language = language if language in {"en", "bn"} else "en"
    page_path = path or request.path
    site_url = settings.CANOPY_SITE_URL.rstrip("/")

    def localized_url(code):
        return f"{site_url}{page_path}?{urlencode({'lang': code})}"

    description = " ".join(gettext(description).split())
    if len(description) > 155:
        description = description[:152].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"

    image = image or static("trees/icons/canopy-social.png")
    return {
        "title": gettext(title) % (title_args or {}),
        "description": description,
        "image": _absolute_url(image),
        "image_alt": image_alt or gettext(title),
        "url": localized_url(language),
        "type": card_type,
        "indexable": indexable,
        "locale": "bn_BD" if language == "bn" else "en_US",
        "alternates": [
            {"language": "en", "url": localized_url("en")},
            {"language": "bn", "url": localized_url("bn")},
            {"language": "x-default", "url": localized_url("en")},
        ],
        "json_ld": _json_ld_script(structured_data),
    }
