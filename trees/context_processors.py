from urllib.parse import urlparse
from django.urls import reverse

from django.conf import settings
from .appearance import (
    ACCENT_PALETTES,
    APPEARANCE_DEFAULTS,
    APPEARANCE_MODES,
    normalize_appearance_preferences,
)
from .models import Profile


def mobile_navigation(request):
    unread_notifications = 0
    if request.user.is_authenticated:
        unread_notifications = request.user.notifications.filter(is_read=False).count()
    return {"mobile_unread_notifications": unread_notifications}


def footer_configuration(request):
    urls = {
        name: value
        for name, value in settings.CANOPY_FOOTER_URLS.items()
        if urlparse(value).scheme == "https" and urlparse(value).netloc
    }
    return {
        "canopy_footer_urls": urls,
        "canopy_support_email": settings.CANOPY_SUPPORT_EMAIL,
    }


def canopy_features(request):
    return {"canopy_features": settings.CANOPY_FEATURE_FLAGS}


def appearance_preferences(request):
    preferences = APPEARANCE_DEFAULTS.copy()
    has_saved_preferences = False
    if request.user.is_authenticated:
        stored = Profile.objects.filter(user=request.user).values_list(
            "appearance_preferences", flat=True
        ).first()
        if isinstance(stored, dict) and stored:
            preferences = normalize_appearance_preferences(stored)
            has_saved_preferences = True
    bootstrap = {
        "authenticated": request.user.is_authenticated,
        "saved": has_saved_preferences,
        "preferences": preferences,
        "save_url": reverse("save_appearance_preferences"),
    }
    return {
        "canopy_appearance_preferences": preferences,
        "canopy_appearance_bootstrap": bootstrap,
        "appearance_modes": APPEARANCE_MODES,
        "accent_palettes": ACCENT_PALETTES,
    }
