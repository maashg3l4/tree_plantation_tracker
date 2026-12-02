import logging
import os
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from textwrap import shorten

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError


logger = logging.getLogger(__name__)
CARD_SIZE = (1200, 630)
PHOTO_SIZE = (590, 630)
PANEL = (610, 0, 1200, 630)


@lru_cache(maxsize=16)
def _font(size, bold=False):
    bundled_font = Path(__file__).parent / "static" / "trees" / "fonts" / "NotoSansBengali.ttf"
    if os.name == "nt":
        names = ["arialbd.ttf", "NirmalaB.ttf"] if bold else ["arial.ttf", "Nirmala.ttf"]
        candidates = [bundled_font] + [
            Path(os.environ.get("WINDIR", "C:\\Windows")) / "Fonts" / name
            for name in names
        ]
    else:
        names = (
            ["DejaVuSans-Bold.ttf", "NotoSansBengali-Bold.ttf"]
            if bold
            else ["DejaVuSans.ttf", "NotoSansBengali-Regular.ttf"]
        )
        candidates = [bundled_font] + [
            Path("/usr/share/fonts/truetype/dejavu") / names[0],
            Path("/usr/share/fonts/truetype/noto") / names[-1],
            Path("/usr/share/fonts/truetype/noto") / names[0],
        ]
    for candidate in candidates:
        if candidate.is_file():
            try:
                font = ImageFont.truetype(str(candidate), size=size)
                if candidate == bundled_font and bold:
                    font.set_variation_by_name("Bold")
                return font
            except (AttributeError, OSError, ValueError):
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _wrap_text(draw, text, font, width, max_lines):
    words = str(text or "").split()
    lines = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if current and draw.textbbox((0, 0), candidate, font=font)[2] > width:
            lines.append(current)
            current = word
            if len(lines) == max_lines:
                break
        else:
            current = candidate
    if len(lines) < max_lines and current:
        lines.append(current)
    if len(lines) == max_lines and len(words) > sum(len(line.split()) for line in lines):
        lines[-1] = shorten(lines[-1], width=max(8, len(lines[-1]) - 1), placeholder="…")
    return lines


def _paste_photo(canvas, photo_file):
    if not photo_file:
        return False
    try:
        photo_file.open("rb")
        with Image.open(photo_file) as source:
            if source.width * source.height > 25_000_000:
                logger.warning("Skipped an oversized image for a Canopy share card.")
                return False
            photo = ImageOps.fit(source.convert("RGB"), PHOTO_SIZE, centering=(0.5, 0.45))
        canvas.paste(photo, (0, 0))
        return True
    except (Image.DecompressionBombError, OSError, ValueError, UnidentifiedImageError):
        logger.warning("Could not render a Canopy share-card photo.")
        return False
    finally:
        photo_file.close()


def render_social_card(
    *,
    title,
    detail,
    date_text,
    badge,
    footer,
    photo_file=None,
):
    canvas = Image.new("RGB", CARD_SIZE, "#f4f7f1")
    draw = ImageDraw.Draw(canvas)
    has_photo = _paste_photo(canvas, photo_file)
    if not has_photo:
        draw.rectangle((0, 0, PHOTO_SIZE[0], PHOTO_SIZE[1]), fill="#174b32")
        draw.ellipse((145, 110, 465, 430), fill="#2f8152")
        draw.ellipse((225, 75, 490, 340), fill="#69a96d")
        draw.rectangle((282, 325, 325, 535), fill="#9b744c")
        draw.ellipse((88, 335, 330, 555), fill="#3c965b")

    draw.rectangle(PANEL, fill="#f4f7f1")
    draw.rounded_rectangle((665, 58, 820, 102), radius=22, fill="#e1efdf")
    draw.text((686, 69), "CANOPY", font=_font(19, bold=True), fill="#14532d")
    draw.text((665, 140), badge.upper(), font=_font(17, bold=True), fill="#4a7858")

    title_font = _font(51, bold=True)
    title_lines = _wrap_text(draw, title, title_font, 475, 3)
    y = 185
    for line in title_lines:
        draw.text((665, y), line, font=title_font, fill="#173c2a")
        y += 62

    detail_font = _font(25)
    for line in _wrap_text(draw, detail, detail_font, 475, 2):
        draw.text((665, y + 12), line, font=detail_font, fill="#53645a")
        y += 38
    draw.line((665, 482, 1145, 482), fill="#d5dfd4", width=2)
    draw.text((665, 505), date_text, font=_font(22, bold=True), fill="#294f36")
    draw.text((665, 570), footer, font=_font(18), fill="#66806c")

    output = Image.new("RGB", CARD_SIZE, "#f4f7f1")
    output.paste(canvas)
    result = BytesIO()
    output.save(result, format="PNG", optimize=True)
    return result.getvalue()
