from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile, UploadedFile
from django.utils.translation import gettext_lazy as _
from PIL import Image, ImageOps, UnidentifiedImageError


def optimize_image_upload(upload, max_edge):
    if upload is None or not isinstance(upload, UploadedFile):
        return upload

    upload.seek(0)
    try:
        with Image.open(upload) as source:
            if getattr(source, "is_animated", False):
                upload.seek(0)
                return upload
            image = ImageOps.exif_transpose(source)
            image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
            if image.mode == "P":
                image = image.convert("RGBA" if "transparency" in image.info else "RGB")
            elif image.mode not in {"RGB", "RGBA"}:
                image = image.convert("RGB")

            buffer = BytesIO()
            image.save(buffer, format="WEBP", quality=82, method=4)
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError) as error:
        upload.seek(0)
        raise ValidationError(
            _("This image could not be processed. Please choose another image file.")
        ) from error

    original_name = upload.name.rsplit(".", 1)[0]
    return SimpleUploadedFile(
        f"{original_name}.webp",
        buffer.getvalue(),
        content_type="image/webp",
    )
