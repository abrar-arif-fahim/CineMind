"""Tests for profile photos: the Profile model, photo checks (JPEG/PNG/WebP,
2 MB), registration with a photo, and replacing/removing it on the profile
page (login, CSRF and own-photo-only rules).

Uploaded files go to a temporary folder that is deleted after the tests."""

import importlib
import io
import os
import shutil
import tempfile

from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.template import Context, Template
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import Profile, get_profile
from .validators import MAX_PHOTO_SIZE, validate_profile_photo

User = get_user_model()
PASSWORD = "Sunny-Movie-2026"
REGISTER_URL = reverse("accounts:register")
PROFILE_URL = reverse("accounts:profile")
LOGIN_URL = reverse("accounts:login")
TEMP_MEDIA_ROOT = tempfile.mkdtemp(prefix="cinemind-test-media-")


def make_image(image_format="PNG", name=None, size=(40, 40)):
    extension = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif", "BMP": "bmp"}[image_format]
    buffer = io.BytesIO()
    Image.new("RGB", size, (200, 40, 40)).save(buffer, image_format)
    return SimpleUploadedFile(name or f"photo.{extension}", buffer.getvalue())


def make_large_png():
    """A real PNG over 2 MB (random pixels don't compress)."""
    buffer = io.BytesIO()
    Image.frombytes("RGB", (1000, 1000), os.urandom(3_000_000)).save(buffer, "PNG")
    assert buffer.tell() > MAX_PHOTO_SIZE
    return SimpleUploadedFile("large.png", buffer.getvalue())


def registration_data(**extra):
    data = {"username": "burak", "email": "burak@example.com",
            "password1": PASSWORD, "password2": PASSWORD}
    data.update(extra)
    return data


def message_texts(response):
    return [str(m) for m in get_messages(response.wsgi_request)]


def stored(profile):
    return profile.photo.storage.exists(profile.photo.name)


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class PhotoTestCase(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)


# ---------------------------------------------------------------------------
# The Profile model
# ---------------------------------------------------------------------------

class ProfileModelTests(PhotoTestCase):
    def test_every_new_user_gets_a_profile(self):
        user = User.objects.create_user("new", password=PASSWORD)
        self.assertTrue(Profile.objects.filter(user=user).exists())
        self.assertEqual(str(user.profile), "Profile of new")

    def test_superusers_get_a_profile_too(self):
        admin = User.objects.create_superuser("boss", "boss@example.com", PASSWORD)
        self.assertTrue(Profile.objects.filter(user=admin).exists())

    def test_no_photo_by_default(self):
        profile = User.objects.create_user("new", password=PASSWORD).profile
        self.assertFalse(profile.photo)
        self.assertEqual(profile.photo_url, "")

    def test_get_profile_recreates_a_missing_profile(self):
        user = User.objects.create_user("new", password=PASSWORD)
        Profile.objects.filter(user=user).delete()
        user = User.objects.get(pk=user.pk)
        self.assertEqual(get_profile(user).user, user)

    def test_data_migration_creates_profiles_for_existing_users(self):
        user = User.objects.create_user("old", password=PASSWORD)
        Profile.objects.filter(user=user).delete()
        migration = importlib.import_module("accounts.migrations.0002_create_missing_profiles")
        migration.create_missing_profiles(django_apps, None)
        self.assertTrue(Profile.objects.filter(user=user).exists())

    def test_one_profile_per_user(self):
        user = User.objects.create_user("new", password=PASSWORD)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Profile.objects.create(user=user)

    def test_photo_is_stored_under_a_random_name(self):
        profile = User.objects.create_user("new", password=PASSWORD).profile
        profile.photo = make_image("JPEG", name="Burak Inanir passport.jpeg")
        profile.save()
        folder, filename = profile.photo.name.rsplit("/", 1)
        self.assertEqual(folder, f"profile_photos/{profile.user_id}")
        self.assertRegex(filename, r"^[0-9a-f]{32}\.jpg$")
        self.assertNotIn("passport", profile.photo.name)
        self.assertTrue(profile.photo_url.startswith("/media/profile_photos/"))
        self.assertTrue(stored(profile))

    def test_deleting_the_user_deletes_the_photo_file(self):
        profile = User.objects.create_user("new", password=PASSWORD).profile
        profile.photo = make_image("PNG")
        profile.save()
        name, storage = profile.photo.name, profile.photo.storage
        profile.user.delete()
        self.assertFalse(Profile.objects.filter(pk=profile.pk).exists())
        self.assertFalse(storage.exists(name))

    def test_photo_url_in_templates(self):
        """What the navbar uses: empty without a photo, the address with one."""
        user = User.objects.create_user("new", password=PASSWORD)
        template = Template("[{{ user.profile.photo_url }}]")
        self.assertEqual(template.render(Context({"user": user})), "[]")
        user.profile.photo = make_image("PNG")
        user.profile.save()
        self.assertIn("/media/profile_photos/", template.render(Context({"user": user})))


# ---------------------------------------------------------------------------
# Photo checks
# ---------------------------------------------------------------------------

class PhotoValidatorTests(PhotoTestCase):
    def test_accepts_jpeg_png_and_webp(self):
        for image_format in ("JPEG", "PNG", "WEBP"):
            with self.subTest(image_format=image_format):
                validate_profile_photo(make_image(image_format))  # must not raise

    def test_accepts_jpeg_extension(self):
        validate_profile_photo(make_image("JPEG", name="photo.JPEG"))

    def test_rejects_other_image_formats(self):
        for image_format in ("GIF", "BMP"):
            with self.subTest(image_format=image_format), self.assertRaises(ValidationError):
                validate_profile_photo(make_image(image_format))

    def test_rejects_renamed_files(self):
        renamed = [
            make_image("GIF", name="photo.png"),
            make_image("BMP", name="photo.jpg"),
            SimpleUploadedFile("photo.png", b"this is not an image"),
            SimpleUploadedFile("photo.webp", b""),
        ]
        for upload in renamed:
            with self.subTest(name=upload.name), self.assertRaises(ValidationError) as ctx:
                validate_profile_photo(upload)
            self.assertEqual(ctx.exception.messages, ["Upload a valid JPEG, PNG or WebP image."])

    def test_rejects_wrong_extension_even_with_valid_content(self):
        with self.assertRaises(ValidationError):
            validate_profile_photo(make_image("PNG", name="photo.gif"))
        with self.assertRaises(ValidationError):
            validate_profile_photo(make_image("PNG", name="photo"))

    def test_rejects_files_over_2_mb(self):
        with self.assertRaises(ValidationError) as ctx:
            validate_profile_photo(make_large_png())
        self.assertEqual(ctx.exception.messages, ["The photo must be 2 MB or smaller."])

    def test_file_can_still_be_read_after_checking(self):
        upload = make_image("PNG")
        validate_profile_photo(upload)
        self.assertEqual(upload.tell(), 0)


# ---------------------------------------------------------------------------
# Registration with an optional photo
# ---------------------------------------------------------------------------

class RegistrationPhotoTests(PhotoTestCase):
    def test_form_accepts_file_uploads(self):
        response = self.client.get(REGISTER_URL)
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'name="photo"')

    def test_registration_without_photo(self):
        response = self.client.post(REGISTER_URL, registration_data())
        self.assertEqual(response.status_code, 302)
        profile = User.objects.get(username="burak").profile
        self.assertFalse(profile.photo)

    def test_registration_with_photo(self):
        for image_format in ("JPEG", "PNG", "WEBP"):
            with self.subTest(image_format=image_format):
                username = f"user_{image_format.lower()}"
                response = self.client.post(REGISTER_URL, registration_data(
                    username=username, email=f"{username}@example.com", photo=make_image(image_format)))
                self.assertEqual(response.status_code, 302)
                profile = User.objects.get(username=username).profile
                self.assertTrue(profile.photo)
                self.assertTrue(stored(profile))
                self.client.logout()

    def test_invalid_photo_blocks_registration(self):
        bad_photos = {
            "gif": make_image("GIF"),
            "renamed gif": make_image("GIF", name="photo.png"),
            "not an image": SimpleUploadedFile("photo.jpg", b"hello"),
            "over 2 MB": make_large_png(),
        }
        for name, photo in bad_photos.items():
            with self.subTest(name):
                response = self.client.post(REGISTER_URL, registration_data(photo=photo))
                self.assertEqual(response.status_code, 200)  # form shown again
                self.assertEqual(len(response.context["form"].errors["photo"]), 1)
                self.assertFalse(User.objects.filter(username="burak").exists())


# ---------------------------------------------------------------------------
# Replacing and removing the photo on the profile page
# ---------------------------------------------------------------------------

class ProfilePhotoUpdateTests(PhotoTestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("burak", password=PASSWORD)
        cls.other = User.objects.create_user("yeasin", password=PASSWORD)

    def setUp(self):
        self.client.force_login(self.user)

    def profile(self, user=None):
        return Profile.objects.get(user=user or self.user)

    def test_profile_page_offers_the_upload_form(self):
        response = self.client.get(PROFILE_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["profile"], self.profile())
        self.assertEqual(response.context["photo_accept"], "image/jpeg,image/png,image/webp")
        self.assertContains(response, 'enctype="multipart/form-data"')

    def test_upload_photo(self):
        response = self.client.post(PROFILE_URL, {"photo": make_image("PNG")})
        self.assertRedirects(response, PROFILE_URL)
        self.assertIn("Your profile photo was updated.", message_texts(response))
        profile = self.profile()
        self.assertTrue(profile.photo)
        self.assertTrue(stored(profile))
        self.assertContains(self.client.get(PROFILE_URL), profile.photo_url)

    def test_replacing_deletes_the_old_file(self):
        self.client.post(PROFILE_URL, {"photo": make_image("JPEG")})
        old = self.profile()
        self.client.post(PROFILE_URL, {"photo": make_image("WEBP")})
        new = self.profile()
        self.assertNotEqual(old.photo.name, new.photo.name)
        self.assertTrue(new.photo.name.endswith(".webp"))
        self.assertFalse(old.photo.storage.exists(old.photo.name))
        self.assertTrue(stored(new))

    def test_remove_photo(self):
        self.client.post(PROFILE_URL, {"photo": make_image("PNG")})
        old = self.profile()
        response = self.client.post(PROFILE_URL, {"remove_photo": "on"})
        self.assertRedirects(response, PROFILE_URL)
        self.assertIn("Your profile photo was removed.", message_texts(response))
        self.assertFalse(self.profile().photo)
        self.assertFalse(old.photo.storage.exists(old.photo.name))

    def test_remove_when_there_is_no_photo(self):
        response = self.client.post(PROFILE_URL, {"remove_photo": "on"})
        self.assertRedirects(response, PROFILE_URL)
        self.assertIn("You don’t have a profile photo yet.", message_texts(response))

    def test_empty_post_asks_for_a_photo(self):
        response = self.client.post(PROFILE_URL, {})
        self.assertRedirects(response, PROFILE_URL)
        self.assertIn("Choose a photo to upload.", message_texts(response))

    def test_invalid_upload_keeps_the_current_photo(self):
        self.client.post(PROFILE_URL, {"photo": make_image("PNG")})
        before = self.profile().photo.name
        cases = {
            "gif": (make_image("GIF"), "Upload a valid JPEG, PNG or WebP image."),
            "renamed": (make_image("GIF", name="photo.jpg"), "Upload a valid JPEG, PNG or WebP image."),
            "text": (SimpleUploadedFile("photo.png", b"hello"), "Upload a valid JPEG, PNG or WebP image."),
            "too large": (make_large_png(), "The photo must be 2 MB or smaller."),
        }
        for name, (photo, message) in cases.items():
            with self.subTest(name):
                response = self.client.post(PROFILE_URL, {"photo": photo})
                self.assertRedirects(response, PROFILE_URL)
                self.assertIn(message, message_texts(response))
                self.assertEqual(self.profile().photo.name, before)
                self.assertTrue(stored(self.profile()))

    def test_anonymous_upload_goes_to_login(self):
        self.client.logout()
        response = self.client.post(PROFILE_URL, {"photo": make_image("PNG")})
        self.assertRedirects(response, f"{LOGIN_URL}?next={PROFILE_URL}")
        self.assertFalse(Profile.objects.exclude(photo="").exists())

    def test_upload_needs_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        response = csrf_client.post(PROFILE_URL, {"photo": make_image("PNG")})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.profile().photo)

    def test_users_can_only_change_their_own_photo(self):
        other_client = Client()
        other_client.force_login(self.other)
        other_client.post(PROFILE_URL, {"photo": make_image("PNG")})
        others_photo = self.profile(self.other).photo.name

        # burak uploads and even tries to name yeasin's account: only burak's profile changes
        self.client.post(PROFILE_URL, {"photo": make_image("JPEG"), "user": self.other.pk,
                                       "profile": self.profile(self.other).pk})
        self.assertEqual(self.profile(self.other).photo.name, others_photo)
        self.assertTrue(self.profile().photo.name.endswith(".jpg"))

        # and removing only removes burak's photo
        self.client.post(PROFILE_URL, {"remove_photo": "on"})
        self.assertEqual(self.profile(self.other).photo.name, others_photo)
        self.assertTrue(stored(self.profile(self.other)))

    def test_get_is_still_read_only(self):
        self.client.get(PROFILE_URL, {"remove_photo": "on"})
        self.client.post(PROFILE_URL, {"photo": make_image("PNG")})
        self.client.get(PROFILE_URL, {"remove_photo": "on"})
        self.assertTrue(self.profile().photo)
