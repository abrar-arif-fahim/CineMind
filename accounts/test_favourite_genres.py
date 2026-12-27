"""Tests for favourite genres (FR-04): the database link, the page that
saves them, the profile dashboard variables, and the login/CSRF/own-data rules."""

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from catalogue.models import Genre

from .models import Profile

User = get_user_model()
PASSWORD = "Sunny-Movie-2026"
GENRES_URL = reverse("accounts:favourite_genres")
PROFILE_URL = reverse("accounts:profile")
LOGIN_URL = reverse("accounts:login")


def message_texts(response):
    return [str(m) for m in get_messages(response.wsgi_request)]


class FavouriteGenresTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("burak", password=PASSWORD)
        cls.other = User.objects.create_user("yeasin", password=PASSWORD)
        cls.action = Genre.objects.create(name="Action", tmdb_id=28)
        cls.drama = Genre.objects.create(name="Drama", tmdb_id=18)
        cls.comedy = Genre.objects.create(name="Comedy", tmdb_id=35)

    def setUp(self):
        self.client.force_login(self.user)

    def favourites(self, user=None):
        return set(Profile.objects.get(user=user or self.user).favourite_genres.all())


class FavouriteGenresModelTests(FavouriteGenresTestCase):
    def test_stored_in_the_genre_preference_table(self):
        self.assertEqual(Profile.favourite_genres.through._meta.db_table, "accounts_genrepreference")

    def test_each_genre_is_stored_once_per_user(self):
        profile = self.user.profile
        profile.favourite_genres.add(self.action, self.action)
        self.assertEqual(profile.favourite_genres.count(), 1)

    def test_genre_knows_its_fans(self):
        self.user.profile.favourite_genres.add(self.drama)
        self.other.profile.favourite_genres.add(self.drama)
        self.assertEqual(self.drama.fan_profiles.count(), 2)

    def test_deleting_a_genre_removes_it_from_favourites(self):
        self.user.profile.favourite_genres.add(self.drama, self.action)
        self.drama.delete()
        self.assertEqual(self.favourites(), {self.action})

    def test_deleting_a_user_keeps_the_genres(self):
        self.other.profile.favourite_genres.add(self.drama)
        self.other.delete()
        self.assertTrue(Genre.objects.filter(pk=self.drama.pk).exists())


class FavouriteGenresPageTests(FavouriteGenresTestCase):
    def test_login_required(self):
        self.client.logout()
        self.assertRedirects(self.client.get(GENRES_URL), f"{LOGIN_URL}?next={GENRES_URL}")
        response = self.client.post(GENRES_URL, {"favourite_genres": [self.action.pk]})
        self.assertRedirects(response, f"{LOGIN_URL}?next={GENRES_URL}")
        self.assertEqual(Profile.objects.exclude(favourite_genres=None).count(), 0)

    def test_page_lists_every_genre_with_current_choices_checked(self):
        self.user.profile.favourite_genres.add(self.drama)
        response = self.client.get(GENRES_URL)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/favourite_genres.html")
        content = response.content.decode()
        for genre in (self.action, self.drama, self.comedy):
            self.assertIn(f'value="{genre.pk}"', content)
        self.assertContains(response, f'value="{self.drama.pk}" checked')
        self.assertNotContains(response, f'value="{self.action.pk}" checked')

    def test_save_genres(self):
        response = self.client.post(GENRES_URL, {"favourite_genres": [self.action.pk, self.drama.pk]})
        self.assertRedirects(response, PROFILE_URL)
        self.assertEqual(self.favourites(), {self.action, self.drama})
        self.assertIn("Your favourite genres were saved.", message_texts(response))

    def test_saving_replaces_the_previous_choice(self):
        self.user.profile.favourite_genres.add(self.action, self.drama)
        self.client.post(GENRES_URL, {"favourite_genres": [self.comedy.pk]})
        self.assertEqual(self.favourites(), {self.comedy})

    def test_sending_nothing_clears_them(self):
        self.user.profile.favourite_genres.add(self.action)
        response = self.client.post(GENRES_URL, {})
        self.assertRedirects(response, PROFILE_URL)
        self.assertEqual(self.favourites(), set())
        self.assertIn("Your favourite genres were cleared.", message_texts(response))

    def test_unknown_genre_ids_are_rejected(self):
        self.user.profile.favourite_genres.add(self.action)
        for bad in (["99999"], ["drama"], [str(self.drama.pk), "99999"]):
            with self.subTest(bad=bad):
                response = self.client.post(GENRES_URL, {"favourite_genres": bad})
                self.assertEqual(response.status_code, 200)  # page shown again
                self.assertIn("favourite_genres", response.context["form"].errors)
                self.assertIn("Choose genres from the list.", message_texts(response))
                self.assertEqual(self.favourites(), {self.action})

    def test_safe_next_is_followed(self):
        response = self.client.post(GENRES_URL, {"favourite_genres": [self.action.pk], "next": "/movies/"})
        self.assertRedirects(response, "/movies/", fetch_redirect_response=False)

    def test_unsafe_next_is_ignored(self):
        response = self.client.post(GENRES_URL, {"favourite_genres": [self.action.pk],
                                                 "next": "https://evil.example/"})
        self.assertRedirects(response, PROFILE_URL)

    def test_csrf_token_is_required(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        response = csrf_client.post(GENRES_URL, {"favourite_genres": [self.action.pk]})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.favourites(), set())

    def test_users_only_change_their_own_genres(self):
        self.other.profile.favourite_genres.add(self.comedy)
        self.client.post(GENRES_URL, {"favourite_genres": [self.action.pk], "user": self.other.pk})
        self.assertEqual(self.favourites(self.other), {self.comedy})
        self.assertEqual(self.favourites(), {self.action})

    def test_missing_profile_is_recreated(self):
        Profile.objects.filter(user=self.user).delete()
        response = self.client.post(GENRES_URL, {"favourite_genres": [self.drama.pk]})
        self.assertRedirects(response, PROFILE_URL)
        self.assertEqual(self.favourites(), {self.drama})


class ProfileDashboardGenreTests(FavouriteGenresTestCase):
    def test_dashboard_variables(self):
        self.user.profile.favourite_genres.add(self.drama, self.action)
        context = self.client.get(PROFILE_URL).context
        self.assertEqual([g.name for g in context["favourite_genres"]], ["Action", "Drama"])
        self.assertEqual(context["favourite_genre_ids"], {self.action.pk, self.drama.pk})
        self.assertEqual([g.name for g in context["all_genres"]], ["Action", "Comedy", "Drama"])
        self.assertFalse(context["needs_favourite_genres"])

    def test_dashboard_prompts_when_no_genres(self):
        response = self.client.get(PROFILE_URL)
        self.assertTrue(response.context["needs_favourite_genres"])
        self.assertContains(response, "Pick a few genres you like")
        self.assertContains(response, f'href="{GENRES_URL}?next=/accounts/profile/"')

    def test_dashboard_shows_only_own_genres(self):
        self.other.profile.favourite_genres.add(self.comedy)
        context = self.client.get(PROFILE_URL).context
        self.assertEqual(context["favourite_genres"], [])

    def test_dashboard_queries_do_not_grow_with_genres(self):
        def count():
            with CaptureQueriesContext(connection) as queries:
                self.client.get(PROFILE_URL)
            return len(queries)

        self.user.profile.favourite_genres.add(self.action)
        few = count()
        for i in range(8):
            self.user.profile.favourite_genres.add(Genre.objects.create(name=f"Genre {i}"))
        self.assertEqual(few, count())
