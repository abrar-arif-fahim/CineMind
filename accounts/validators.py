"""Checks for uploaded profile photos.

A photo must be a real JPEG, PNG or WebP image of at most 2 MB. The file's
content is opened with Pillow, so a renamed file (for example a GIF or a text
file called "photo.png") is rejected, not just files with the wrong extension.
"""

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

MAX_PHOTO_SIZE = 2 * 1024 * 1024  # 2 MB
ALLOWED_PHOTO_FORMATS = ("JPEG", "PNG", "WEBP")
ALLOWED_PHOTO_EXTENSIONS = ["jpg", "jpeg", "png", "webp"]
PHOTO_ACCEPT = "image/jpeg,image/png,image/webp"  # for <input type="file" accept="...">
PHOTO_HELP_TEXT = "JPEG, PNG or WebP, up to 2 MB."

INVALID_IMAGE_MESSAGE = "Upload a valid JPEG, PNG or WebP image."


def validate_profile_photo(file):
    """Reject a wrong file extension, photos over 2 MB and anything that isn't
    really a JPEG, PNG or WebP image. Each problem gives one clear message."""
    if getattr(file, "_committed", False):
        return  # a photo already saved earlier; it was checked when it was uploaded

    extension = file.name.rsplit(".", 1)[-1].lower() if "." in file.name else ""
    if extension not in ALLOWED_PHOTO_EXTENSIONS:
        raise ValidationError(INVALID_IMAGE_MESSAGE, code="invalid_photo_extension")

    if file.size > MAX_PHOTO_SIZE:
        raise ValidationError("The photo must be 2 MB or smaller.", code="photo_too_large")

    try:
        file.seek(0)
        with Image.open(file) as image:
            image_format = image.format
            image.verify()  # reads the whole file and fails on broken data
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        raise ValidationError(INVALID_IMAGE_MESSAGE, code="invalid_photo")
    finally:
        file.seek(0)

    if image_format not in ALLOWED_PHOTO_FORMATS:
        raise ValidationError(INVALID_IMAGE_MESSAGE, code="invalid_photo_format")


PHOTO_VALIDATORS = [validate_profile_photo]

# Django's own message for files Pillow can't read at all, reworded to match ours.
PHOTO_ERROR_MESSAGES = {"invalid_image": INVALID_IMAGE_MESSAGE}
