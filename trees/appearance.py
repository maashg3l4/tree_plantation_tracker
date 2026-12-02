from copy import deepcopy
from django.utils.translation import gettext_lazy as _


APPEARANCE_MODES = (
    ("light", _("Light")),
    ("dark", _("Dark")),
    ("system", _("System")),
    ("amoled", _("AMOLED black")),
    ("seasonal", _("Bangladesh seasons")),
)

ACCENT_PALETTES = (
    ("forest", _("Forest"), _("Deep, familiar green")),
    ("moss", _("Moss"), _("Quiet, earthy olive")),
    ("mint", _("Mint"), _("Fresh and bright")),
    ("monsoon-blue", _("Monsoon Blue"), _("Rain-washed blue")),
    ("sunset-orange", _("Sunset Orange"), _("Warm sunset orange")),
    ("lotus-pink", _("Lotus Pink"), _("Soft lotus pink")),
    ("mango-yellow", _("Mango Yellow"), _("Golden mango")),
    ("midnight-teal", _("Midnight Teal"), _("Deep, calm teal")),
)

APPEARANCE_DEFAULTS = {
    "mode": "system",
    "accent": "forest",
    "font_size": 100,
    "dyslexia_font": False,
    "density": "comfortable",
    "reduce_motion": False,
}

_MODE_VALUES = {value for value, _ in APPEARANCE_MODES}
_ACCENT_VALUES = {value for value, _, _ in ACCENT_PALETTES}
_DENSITY_VALUES = {"comfortable", "compact"}
_BOOLEAN_KEYS = {"dyslexia_font", "reduce_motion"}
_ALLOWED_KEYS = set(APPEARANCE_DEFAULTS)


def normalize_appearance_preferences(value):
    """Return safe defaults for legacy or malformed stored preference data."""
    if not isinstance(value, dict):
        return deepcopy(APPEARANCE_DEFAULTS)

    preferences = deepcopy(APPEARANCE_DEFAULTS)
    mode = value.get("mode")
    if isinstance(mode, str) and mode in _MODE_VALUES:
        preferences["mode"] = mode
    accent = value.get("accent")
    if isinstance(accent, str) and accent in _ACCENT_VALUES:
        preferences["accent"] = accent
    density = value.get("density")
    if isinstance(density, str) and density in _DENSITY_VALUES:
        preferences["density"] = density
    for key in _BOOLEAN_KEYS:
        if isinstance(value.get(key), bool):
            preferences[key] = value[key]
    font_size = value.get("font_size")
    if isinstance(font_size, int) and not isinstance(font_size, bool):
        preferences["font_size"] = max(90, min(125, font_size))
    return preferences


def validate_appearance_preferences(value, current=None):
    """Merge a partial update with current preferences or reject invalid input."""
    if not isinstance(value, dict) or set(value) - _ALLOWED_KEYS:
        raise ValueError("Appearance preferences have an invalid shape.")

    preferences = normalize_appearance_preferences(current)
    for key, new_value in value.items():
        if key == "mode" and (
            not isinstance(new_value, str) or new_value not in _MODE_VALUES
        ):
            raise ValueError("Choose a supported theme mode.")
        if key == "accent" and (
            not isinstance(new_value, str) or new_value not in _ACCENT_VALUES
        ):
            raise ValueError("Choose a supported accent palette.")
        if key == "density" and (
            not isinstance(new_value, str) or new_value not in _DENSITY_VALUES
        ):
            raise ValueError("Choose a supported feed density.")
        if key in _BOOLEAN_KEYS and not isinstance(new_value, bool):
            raise ValueError("Appearance toggles must be true or false.")
        if key == "font_size" and (
            not isinstance(new_value, int)
            or isinstance(new_value, bool)
            or not 90 <= new_value <= 125
        ):
            raise ValueError("Text size must be between 90 and 125.")
        preferences[key] = new_value
    return preferences


TREE_COLOR_TAG_CHOICES = (("", _("No color")),) + tuple(
    (value, label) for value, label, _description in ACCENT_PALETTES
)
