# Favourite genres and recommendation data

Final sprint, backend part. This file is for **Yeasin** (favourite genres on
the profile dashboard) and **Abrar** (the data the recommendation engine
reads). Earlier contracts still apply: `accounts-engagement-pages.md`
(login, ratings, watchlist) and `profile-photos.md`.

If a name needs to change, agree on it first and update this file in the same
pull request.

---

## For the frontend: favourite genres (FR-04)

Each user's favourite genres are stored in the `accounts_genrepreference`
table (profile ↔ genre, each pair once). Choosing them is optional; they are
used to recommend movies before the user has rated anything.

### Page

| Page              | URL                         | URL name                   | Template                         | Login |
|-------------------|-----------------------------|----------------------------|----------------------------------|-------|
| Favourite genres  | `/accounts/profile/genres/` | `accounts:favourite_genres`| `accounts/favourite_genres.html` | yes   |

GET shows the choices. POST (with `{% csrf_token %}`) saves them: one
checkbox per genre, all named **`favourite_genres`**, value = the genre's
`pk`. Sending no checkbox clears the choice. Afterwards the user goes back to
a `next` field if the form sends one (only our own site), otherwise to the
profile page, with a message:

| Result                 | Message (tag)                               |
|------------------------|---------------------------------------------|
| genres saved           | Your favourite genres were saved. (success) |
| nothing chosen         | Your favourite genres were cleared. (info)  |
| unknown genre id       | Choose genres from the list. (error)        |

A starter page exists in `accounts/templates/accounts/favourite_genres.html`;
your version in `templates/accounts/favourite_genres.html` replaces it
automatically. You can also put the form straight on the profile dashboard
(snippet below), because the dashboard has all the variables it needs.

### New profile dashboard variables (`accounts/profile.html`)

| Variable                 | What it is                                              |
|--------------------------|---------------------------------------------------------|
| `favourite_genres`       | the user's favourite genres, A–Z (`genre.pk`, `genre.name`) |
| `favourite_genre_ids`    | their ids, to tick the right checkboxes                 |
| `all_genres`             | every genre, A–Z, for the checkboxes                    |
| `needs_favourite_genres` | `True` when none are chosen (show a "pick genres" prompt) |

### Snippet: choose genres on the dashboard

```django
<form method="post" action="{% url 'accounts:favourite_genres' %}">
    {% csrf_token %}
    <input type="hidden" name="next" value="{{ request.path }}">
    <fieldset class="d-flex flex-wrap gap-2">
        <legend class="visually-hidden">Favourite genres</legend>
        {% for genre in all_genres %}
        <input type="checkbox" class="btn-check" name="favourite_genres" id="genre-{{ genre.pk }}" value="{{ genre.pk }}"{% if genre.pk in favourite_genre_ids %} checked{% endif %}>
        <label class="btn catalogue-outline-btn" for="genre-{{ genre.pk }}">{{ genre.name }}</label>
        {% endfor %}
    </fieldset>
    <button type="submit" class="btn home-browse-btn mt-3">Save genres</button>
</form>
```

### Snippet: show them

```django
{% if needs_favourite_genres %}
<p>Pick a few genres you like so we can recommend movies. <a href="{% url 'accounts:favourite_genres' %}?next={{ request.path|urlencode }}">Choose genres</a></p>
{% else %}
{% for genre in favourite_genres %}<a class="movie-genre" href="{% url 'catalogue:movie_list' %}?genre={{ genre.pk }}">{{ genre.name }}</a>{% endfor %}
{% endif %}
```

---

## For the recommendation engine: data functions

Everything the engine needs is in `engagement/recommendation_data.py`, so it
never has to query ratings, watchlists or genres itself. Each function uses a
fixed number of database queries (tested), whatever the amount of data.

```python
from engagement.recommendation_data import (
    POSITIVE_SCORE,          # 4: ratings of 4 or 5 count as "liked"
    get_user_preferences,    # one user's data
    get_movie_documents,     # one text per movie, for TF-IDF
    get_all_ratings,         # every rating, for evaluation
)
```

### `get_user_preferences(user) -> UserPreferences`

Works for logged-in users and anonymous visitors (empty, cold start). 3 queries.

| Field / property         | Type            | Meaning                                                    |
|--------------------------|-----------------|------------------------------------------------------------|
| `user_id`                | `int` / `None`  | `None` for anonymous visitors                              |
| `ratings`                | `dict[int,int]` | movie id → score (1–5) for every rated movie               |
| `liked_movie_ids`        | `list[int]`     | rated ≥ 4, best score first, then most recent              |
| `favourite_genre_ids`    | `list[int]`     | the user's favourite genres, A–Z by name                   |
| `favourite_genre_names`  | `list[str]`     | same genres, by name                                       |
| `watchlist_movie_ids`    | `list[int]`     | saved movies, newest first                                 |
| `rated_movie_ids`        | `set[int]`      | all rated movies                                           |
| `excluded_movie_ids`     | `set[int]`      | never recommend these: already rated (FR-09); add `watchlist_movie_ids` if saved movies should also be left out |
| `is_cold_start`          | `bool`          | no liked movie yet → use favourite genres (or a general list) |

### `get_movie_documents(movies=None) -> list[MovieDocument]`

All movies (or the given queryset), **ordered by id**, so row *i* of a TF-IDF
matrix is always the same movie. 2 queries.

| Field         | Type        | Meaning                                                 |
|---------------|-------------|---------------------------------------------------------|
| `movie_id`    | `int`       |                                                         |
| `title`       | `str`       |                                                         |
| `genre_ids`   | `list[int]` | A–Z by genre name                                       |
| `genre_names` | `list[str]` |                                                         |
| `overview`    | `str`       | `""` when missing                                       |
| `text`        | `str`       | genre names + overview: the text to vectorise (Stage 1 approach); `""` if a movie has neither |

### `get_all_ratings() -> list[tuple[int, int, int]]`

Every rating as `(user_id, movie_id, score)`, for offline evaluation.

### Example

```python
prefs = get_user_preferences(request.user)
docs = get_movie_documents()
candidates = [d for d in docs if d.movie_id not in prefs.excluded_movie_ids]

if prefs.is_cold_start:
    # rank candidates sharing prefs.favourite_genre_ids
    ...
else:
    # TF-IDF on [d.text for d in docs], cosine similarity between
    # prefs.liked_movie_ids and candidates, keep the top 10 (FR-09)
    ...
```

---

## Settings change (for deployment)

`SECRET_KEY`, `DEBUG` and `ALLOWED_HOSTS` now come from environment variables.
Nothing changes when running locally: without the variables, the old
development values are used. On a real server set:

| Variable               | Example                                   |
|------------------------|-------------------------------------------|
| `DJANGO_SECRET_KEY`    | a new long random string (never the committed one) |
| `DJANGO_DEBUG`         | `False`                                   |
| `DJANGO_ALLOWED_HOSTS` | `cinemind.example.com,www.cinemind.example.com` |

`TIME_ZONE` is now `Europe/Warsaw`, so dates such as "Added 3 Dec" show
Polish time (the database still stores UTC).
