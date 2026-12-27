"""Data for the recommendation engine (FR-09, FR-10).

The engine (TF-IDF + cosine similarity, in the recommendations app) reads
everything it needs through these functions, so it never has to know how
ratings, watchlists or favourite genres are stored:

    from engagement.recommendation_data import (
        get_user_preferences, get_movie_documents, get_all_ratings,
    )

    prefs = get_user_preferences(request.user)
    docs = get_movie_documents()          # one text per movie, for TF-IDF
    candidates = [d for d in docs if d.movie_id not in prefs.excluded_movie_ids]
    if prefs.is_cold_start:
        ...use prefs.favourite_genre_ids...
    else:
        ...compare candidates with prefs.liked_movie_ids...

Every function uses a fixed, small number of database queries, whatever the
number of movies or ratings.
"""

from dataclasses import dataclass, field

from django.db.models import Prefetch

from accounts.models import Profile
from catalogue.models import Genre, Movie

from .models import Rating, WatchlistEntry

# Ratings of 4 or 5 count as "the user liked this movie".
POSITIVE_SCORE = 4


@dataclass(frozen=True)
class UserPreferences:
    """Everything the engine needs to know about one user."""

    user_id: int | None
    ratings: dict[int, int] = field(default_factory=dict)
    """movie id → score (1–5), for every movie the user rated."""

    liked_movie_ids: list[int] = field(default_factory=list)
    """Movies rated POSITIVE_SCORE or higher: best score first, then most recent."""

    favourite_genre_ids: list[int] = field(default_factory=list)
    favourite_genre_names: list[str] = field(default_factory=list)

    watchlist_movie_ids: list[int] = field(default_factory=list)
    """Movies the user saved, newest first."""

    @property
    def rated_movie_ids(self) -> set[int]:
        return set(self.ratings)

    @property
    def excluded_movie_ids(self) -> set[int]:
        """Movies never to recommend: the ones already rated (FR-09).
        Add watchlist_movie_ids too if saved movies should be left out."""
        return set(self.ratings)

    @property
    def is_cold_start(self) -> bool:
        """True when the user has not liked any movie yet. The engine then
        falls back to favourite genres (or, with none, a general list)."""
        return not self.liked_movie_ids


@dataclass(frozen=True)
class MovieDocument:
    """One movie as the engine sees it."""

    movie_id: int
    title: str
    genre_ids: list[int]
    genre_names: list[str]
    overview: str

    @property
    def text(self) -> str:
        """The text to vectorise with TF-IDF: genre names, then the overview
        (the approach in our Stage 1 report). Genre names come first so a
        movie without an overview still has something to compare."""
        return " ".join([*self.genre_names, self.overview]).strip()


def get_user_preferences(user) -> UserPreferences:
    """Ratings, liked movies, favourite genres and watchlist of `user`.

    A visitor who is not logged in gets empty preferences (cold start).
    """
    if not getattr(user, "is_authenticated", False):
        return UserPreferences(user_id=None)

    ratings = list(
        Rating.objects.filter(user=user)
        .order_by("-score", "-updated_at", "-pk")
        .values_list("movie_id", "score")
    )
    favourite_genres = list(
        Genre.objects.filter(fan_profiles__user=user).order_by("name").values_list("pk", "name")
    )
    watchlist = list(
        WatchlistEntry.objects.filter(user=user).values_list("movie_id", flat=True)
    )

    return UserPreferences(
        user_id=user.pk,
        ratings={movie_id: score for movie_id, score in ratings},
        liked_movie_ids=[movie_id for movie_id, score in ratings if score >= POSITIVE_SCORE],
        favourite_genre_ids=[pk for pk, _ in favourite_genres],
        favourite_genre_names=[name for _, name in favourite_genres],
        watchlist_movie_ids=watchlist,
    )


def get_movie_documents(movies=None) -> list[MovieDocument]:
    """One MovieDocument per movie (all movies, or the given queryset), in a
    stable order (by id), so row i of a TF-IDF matrix is always the same movie."""
    queryset = movies if movies is not None else Movie.objects.all()
    queryset = queryset.order_by("pk").prefetch_related(
        Prefetch("genres", queryset=Genre.objects.order_by("name"))
    )
    return [
        MovieDocument(
            movie_id=movie.pk,
            title=movie.title,
            genre_ids=[genre.pk for genre in movie.genres.all()],
            genre_names=[genre.name for genre in movie.genres.all()],
            overview=movie.overview or "",
        )
        for movie in queryset
    ]


def get_all_ratings() -> list[tuple[int, int, int]]:
    """Every rating as (user id, movie id, score), for evaluating the engine."""
    return list(Rating.objects.order_by("pk").values_list("user_id", "movie_id", "score"))


def get_users_with_favourite_genre(genre) -> list[int]:
    """Ids of users who picked `genre` as a favourite (useful for statistics)."""
    return list(Profile.objects.filter(favourite_genres=genre).values_list("user_id", flat=True))
