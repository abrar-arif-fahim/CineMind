# Profile photos: backend ↔ frontend contract

What the backend provides for profile photos, so the templates can use it
without guessing. If a name needs to change, agree on it first and update this
file in the same pull request.

## What the backend does

- Every user has one **Profile** (`user.profile`), created automatically with
  the user. Users who registered earlier got one through a migration.
- `Profile.photo` is an optional image. The file is kept by Django's storage
  in `MEDIA_ROOT` (`media/` in development, ignored by Git); the database only
  stores its path, e.g. `profile_photos/7/3f9c…e1.webp`. The file name is
  random, so the original name is never shown.
- A photo must be a real **JPEG, PNG or WebP** image of at most **2 MB**.
  Pillow checks the file's content, so a renamed GIF or text file is rejected.
- Replacing or removing a photo deletes the old file. Deleting a user deletes
  their photo.
- During development, `runserver` serves photos at `/media/…` (only while
  `DEBUG = True`).

After pulling: `pip install -r requirements.txt` (adds Pillow) and
`python manage.py migrate`.

## Variables

| Where            | Variable                  | What it is                                              |
|------------------|---------------------------|---------------------------------------------------------|
| every page       | `user.profile.photo_url`  | the photo's address, or `""` when there is no photo     |
| every page       | `user.profile.photo`      | true when the user has a photo (use in `{% if %}`)      |
| profile page     | `profile`                 | the logged-in user's profile (same as `user.profile`)   |
| profile page     | `photo_accept`            | `"image/jpeg,image/png,image/webp"` for the file input  |
| profile page     | `photo_help_text`         | `"JPEG, PNG or WebP, up to 2 MB."`                      |
| profile page     | `photo_form`              | the same fields as a Django form, if you prefer         |
| register page    | `form.photo.errors`       | the error for a rejected photo                          |

Never call `photo.url` without checking first: it raises an error when there
is no photo. `photo_url` is safe to use anywhere.

## Forms

Both forms need `method="post"`, `enctype="multipart/form-data"` (or the file
is never sent) and `{% csrf_token %}`.

| Form                  | URL                               | Fields                                   |
|-----------------------|-----------------------------------|------------------------------------------|
| Register              | `{% url 'accounts:register' %}`   | existing fields + optional `photo`       |
| Upload / replace      | `{% url 'accounts:profile' %}`    | `photo`                                  |
| Remove                | `{% url 'accounts:profile' %}`    | `remove_photo` (any value)               |

The profile URL still shows the dashboard on GET. A POST changes only the
logged-in user's photo (no user id is read from the form), then redirects back
to the profile page with a message:

| Result                         | Message (tag)                                   |
|--------------------------------|-------------------------------------------------|
| photo uploaded or replaced     | Your profile photo was updated. (success)       |
| photo removed                  | Your profile photo was removed. (success)       |
| remove, but no photo           | You don’t have a profile photo yet. (info)      |
| wrong type or broken file      | Upload a valid JPEG, PNG or WebP image. (error) |
| file over 2 MB                 | The photo must be 2 MB or smaller. (error)      |
| nothing chosen                 | Choose a photo to upload. (error)               |

Visitors who are not logged in are sent to the login page.

## Snippets

### Navbar avatar (links to the dashboard)

```django
<a class="nav-link d-flex align-items-center gap-2" href="{% url 'accounts:profile' %}">
    {% if user.profile.photo %}
    <img src="{{ user.profile.photo_url }}" alt="" width="32" height="32" class="rounded-circle" style="object-fit: cover;">
    {% else %}
    <span class="rounded-circle d-inline-flex align-items-center justify-content-center fw-bold" style="width: 32px; height: 32px;" aria-hidden="true">{{ user.username|first|upper }}</span>
    {% endif %}
    <span>{{ user.username }}</span>
</a>
```

### Register: optional photo field

```django
<form method="post" action="{% url 'accounts:register' %}" enctype="multipart/form-data">
    {% csrf_token %}
    …existing fields…
    <label for="id_photo" class="form-label">Profile photo (optional)</label>
    <input type="file" name="photo" id="id_photo" class="form-control{% if form.photo.errors %} is-invalid{% endif %}" accept="image/jpeg,image/png,image/webp">
    {% for error in form.photo.errors %}<div class="invalid-feedback">{{ error }}</div>{% endfor %}
    <div class="form-text">JPEG, PNG or WebP, up to 2 MB.</div>
    …
</form>
```

Browsers empty file inputs when a form is shown again with errors, so the user
has to choose the photo again in that case.

### Profile dashboard: replace and remove

```django
<form method="post" action="{% url 'accounts:profile' %}" enctype="multipart/form-data">
    {% csrf_token %}
    <input type="file" name="photo" class="form-control" accept="{{ photo_accept }}" required>
    <button type="submit" class="btn home-browse-btn">{% if profile.photo %}Replace photo{% else %}Upload photo{% endif %}</button>
    <p class="form-text">{{ photo_help_text }}</p>
</form>

{% if profile.photo %}
<form method="post" action="{% url 'accounts:profile' %}">
    {% csrf_token %}
    <input type="hidden" name="remove_photo" value="on">
    <button type="submit" class="btn btn-link p-0">Remove photo</button>
</form>
{% endif %}
```

## Production note

`runserver` only serves `/media/` while `DEBUG = True`. On a real server the
web server (or a storage service) must serve `MEDIA_ROOT`; that is a
deployment task, not part of this sprint.

## Tests

`python manage.py test accounts` runs the photo tests in
`accounts/test_profile_photos.py` (uploads go to a temporary folder).
