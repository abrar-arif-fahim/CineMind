import os
import uuid

from django.conf import settings
from django.db import models

from .validators import PHOTO_VALIDATORS


def profile_photo_path(profile, filename):
    """Where a photo is stored: profile_photos/<user id>/<random name>.<ext>.

    The random name stops two uploads from overwriting each other and keeps
    the original file name (which may contain personal details) private.
    """
    extension = os.path.splitext(filename)[1].lower().lstrip(".")
    extension = "jpg" if extension == "jpeg" else extension
    return f"profile_photos/{profile.user_id}/{uuid.uuid4().hex}.{extension}"


class Profile(models.Model):
    """Extra information for a user that Django's built-in User doesn't have.

    Every user has exactly one profile. It is created automatically when the
    user is created (see accounts/signals.py). Only the file's path is stored
    in the database; the image itself is kept in MEDIA_ROOT by Django's storage.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    photo = models.ImageField(
        "profile photo",
        upload_to=profile_photo_path,
        blank=True,
        validators=PHOTO_VALIDATORS,
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Profile of {self.user}"

    @property
    def photo_url(self):
        """The photo's web address, or an empty string when there is no photo."""
        return self.photo.url if self.photo else ""


def get_profile(user):
    """The user's profile, created on the spot if it is somehow missing."""
    profile, _ = Profile.objects.get_or_create(user=user)
    return profile
