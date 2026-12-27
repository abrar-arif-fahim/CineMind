"""Tests for the data the recommendation engine reads (engagement/recommendation_data.py)."""

from dataclasses import FrozenInstanceError

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import TestCase

from catalogue.models import Genre, Movie

from .models import Rating, WatchlistEntry
from .recommendation_data import (
    POSITIVE_SCORE,
    MovieDocument,
    UserPreferences,
    get_all_ratings,
    get_movie_documents,
    get_user_preferences,
    get_users_with_favourite_genre,
)

User = get_user_model()


class RecommendationDataTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("burak", password="Sunny-Movie-2026")
        cls.other = User.objects.create_user("yeasin", password="Sunny-Movie-2026")
        cls.scifi = Genre.objects.create(name="Science Fiction", tmdb_id=878)
        cls.drama = Genre.objects.create(name="Drama", tmdb_id=18)
        cls.action = Genre.objects.create(name="Action", tmdb_id=28)
        cls.matrix = Movie.objects.create(title="The Matrix", overview="A hacker learns the truth.")
        cls.matrix.genres.set([cls.scifi, cls.action])
        cls.whiplash = Movie.objects.create(title="Whiplash", overview="A young drummer.")
        cls.whiplash.genres.set([cls.drama])
        cls.inception = Movie.objects.create(title="Inception", overview="Dreams within dreams.")
        cls.inception.genres.set([cls.scifi])
        cls.untitled = Movie.objects.create(title="Untitled")  # no genres, no overview


class UserPreferencesTests(RecommendationDataTestCase):
    def test_full_preferences(self):
        Rating.objects.create(user=self.user, movie=self.matrix, score=5)
        Rating.objects.create(user=self.user, movie=self.whiplash, score=2)
        Rating.objects.create(user=self.user, movie=self.inception, score=4)
        WatchlistEntry.objects.create(user=self.user, movie=self.untitled)
        self.user.profile.favourite_genres.add(self.scifi, self.drama)

        prefs = get_user_preferences(self.user)

        self.assertEqual(prefs.user_id, self.user.pk)
        self.assertEqual(prefs.ratings, {self.matrix.pk: 5, self.whiplash.pk: 2, self.inception.pk: 4})
        self.assertEqual(prefs.liked_movie_ids, [self.matrix.pk, self.inception.pk])  # best first
        self.assertEqual(prefs.favourite_genre_ids, [self.drama.pk, self.scifi.pk])    # A–Z
        self.assertEqual(prefs.favourite_genre_names, ["Drama", "Science Fiction"])
        self.assertEqual(prefs.watchlist_movie_ids, [self.untitled.pk])
        self.assertEqual(prefs.rated_movie_ids, {self.matrix.pk, self.whiplash.pk, self.inception.pk})
        self.assertEqual(prefs.excluded_movie_ids, prefs.rated_movie_ids)  # FR-09
        self.assertFalse(prefs.is_cold_start)

    def test_positive_score_threshold(self):
        self.assertEqual(POSITIVE_SCORE, 4)
        for score in (1, 2, 3):
            Rating.objects.update_or_create(user=self.user, movie=self.matrix, defaults={"score": score})
            self.assertEqual(get_user_preferences(self.user).liked_movie_ids, [])

    def test_equal_scores_most_recent_first(self):
        Rating.objects.create(user=self.user, movie=self.matrix, score=5)
        Rating.objects.create(user=self.user, movie=self.inception, score=5)
        self.assertEqual(get_user_preferences(self.user).liked_movie_ids,
                         [self.inception.pk, self.matrix.pk])

    def test_new_user_is_cold_start(self):
        prefs = get_user_preferences(self.user)
        self.assertTrue(prefs.is_cold_start)
        self.assertEqual(prefs.ratings, {})
        self.assertEqual(prefs.favourite_genre_ids, [])

    def test_cold_start_with_favourite_genres(self):
        self.user.profile.favourite_genres.add(self.drama)
        Rating.objects.create(user=self.user, movie=self.whiplash, score=3)  # not "liked"
        prefs = get_user_preferences(self.user)
        self.assertTrue(prefs.is_cold_start)
        self.assertEqual(prefs.favourite_genre_ids, [self.drama.pk])
        self.assertEqual(prefs.excluded_movie_ids, {self.whiplash.pk})

    def test_anonymous_visitor(self):
        prefs = get_user_preferences(AnonymousUser())
        self.assertIsNone(prefs.user_id)
        self.assertTrue(prefs.is_cold_start)
        self.assertEqual(prefs.excluded_movie_ids, set())

    def test_only_the_users_own_data(self):
        Rating.objects.create(user=self.other, movie=self.matrix, score=5)
        WatchlistEntry.objects.create(user=self.other, movie=self.whiplash)
        self.other.profile.favourite_genres.add(self.action)
        prefs = get_user_preferences(self.user)
        self.assertEqual(prefs, UserPreferences(user_id=self.user.pk))

    def test_preferences_are_read_only(self):
        prefs = get_user_preferences(self.user)
        with self.assertRaises(FrozenInstanceError):
            prefs.user_id = 99

    def test_query_count_does_not_grow(self):
        self.user.profile.favourite_genres.add(self.scifi)
        Rating.objects.create(user=self.user, movie=self.matrix, score=5)
        with self.assertNumQueries(3):
            get_user_preferences(self.user)
        for i in range(10):
            movie = Movie.objects.create(title=f"Extra {i}")
            Rating.objects.create(user=self.user, movie=movie, score=4)
            WatchlistEntry.objects.create(user=self.user, movie=movie)
        with self.assertNumQueries(3):
            get_user_preferences(self.user)


class MovieDocumentTests(RecommendationDataTestCase):
    def test_one_document_per_movie_in_id_order(self):
        docs = get_movie_documents()
        self.assertEqual([d.movie_id for d in docs],
                         [self.matrix.pk, self.whiplash.pk, self.inception.pk, self.untitled.pk])
        self.assertTrue(all(isinstance(d, MovieDocument) for d in docs))

    def test_document_content(self):
        doc = next(d for d in get_movie_documents() if d.movie_id == self.matrix.pk)
        self.assertEqual(doc.title, "The Matrix")
        self.assertEqual(doc.genre_names, ["Action", "Science Fiction"])
        self.assertEqual(doc.genre_ids, [self.action.pk, self.scifi.pk])
        self.assertEqual(doc.text, "Action Science Fiction A hacker learns the truth.")

    def test_movie_without_genres_or_overview(self):
        doc = next(d for d in get_movie_documents() if d.movie_id == self.untitled.pk)
        self.assertEqual(doc.genre_names, [])
        self.assertEqual(doc.overview, "")
        self.assertEqual(doc.text, "")

    def test_limit_to_a_queryset(self):
        docs = get_movie_documents(Movie.objects.filter(genres=self.scifi))
        self.assertEqual({d.movie_id for d in docs}, {self.matrix.pk, self.inception.pk})

    def test_query_count_does_not_grow(self):
        with self.assertNumQueries(2):
            get_movie_documents()
        for i in range(10):
            Movie.objects.create(title=f"Extra {i}").genres.set([self.drama, self.action])
        with self.assertNumQueries(2):
            self.assertEqual(len(get_movie_documents()), 14)


class OtherDataTests(RecommendationDataTestCase):
    def test_all_ratings(self):
        Rating.objects.create(user=self.user, movie=self.matrix, score=5)
        Rating.objects.create(user=self.other, movie=self.whiplash, score=3)
        self.assertEqual(get_all_ratings(), [(self.user.pk, self.matrix.pk, 5),
                                             (self.other.pk, self.whiplash.pk, 3)])

    def test_users_with_favourite_genre(self):
        self.user.profile.favourite_genres.add(self.drama)
        self.other.profile.favourite_genres.add(self.drama, self.action)
        self.assertEqual(sorted(get_users_with_favourite_genre(self.drama)),
                         sorted([self.user.pk, self.other.pk]))
        self.assertEqual(get_users_with_favourite_genre(self.action), [self.other.pk])
