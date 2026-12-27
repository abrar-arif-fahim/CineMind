from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.db import transaction

from .models import Profile, get_profile
from .validators import PHOTO_ACCEPT, PHOTO_ERROR_MESSAGES, PHOTO_HELP_TEXT, PHOTO_VALIDATORS

User = get_user_model()


class RegistrationForm(UserCreationForm):
    """Sign-up form: username, email, the password twice and an optional photo (FR-03).

    UserCreationForm already checks that the username is free, that both
    passwords match and that the password passes the validators in
    settings.AUTH_PASSWORD_VALIDATORS. Django stores it hashed (NFR-04).
    """

    email = forms.EmailField(
        required=True,
        help_text="Used only for your account. We never show it to other users.",
    )
    photo = forms.ImageField(
        label="Profile photo",
        required=False,
        validators=PHOTO_VALIDATORS,
        error_messages=PHOTO_ERROR_MESSAGES,
        help_text=PHOTO_HELP_TEXT,
        widget=forms.FileInput(attrs={"accept": PHOTO_ACCEPT}),
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    @transaction.atomic
    def save(self, commit=True):
        user = super().save(commit=commit)
        photo = self.cleaned_data.get("photo")
        if commit and photo:
            profile = get_profile(user)  # created automatically with the user
            profile.photo = photo
            profile.save()
        return user


class ProfilePhotoForm(forms.ModelForm):
    """Replace or remove the logged-in user's profile photo.

    Send a new file in `photo` to replace the current one, or `remove_photo`
    to delete it. The old image file is deleted from storage either way, so
    replaced photos don't pile up.
    """

    remove_photo = forms.BooleanField(required=False)

    class Meta:
        model = Profile
        fields = ("photo",)
        widgets = {"photo": forms.FileInput(attrs={"accept": PHOTO_ACCEPT})}
        help_texts = {"photo": PHOTO_HELP_TEXT}
        error_messages = {"photo": PHOTO_ERROR_MESSAGES}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.previous_photo_name = self.instance.photo.name if self.instance.pk else ""

    @property
    def is_removal(self):
        return bool(self.cleaned_data.get("remove_photo")) and not self.files.get("photo")

    def clean(self):
        cleaned_data = super().clean()
        if not self.files.get("photo") and not cleaned_data.get("remove_photo") and not self.errors:
            raise forms.ValidationError("Choose a photo to upload.", code="no_photo")
        return cleaned_data

    def save(self, commit=True):
        profile = super().save(commit=False)
        if self.is_removal:
            profile.photo = ""
        if commit:
            profile.save()
            if self.previous_photo_name and self.previous_photo_name != profile.photo.name:
                profile.photo.storage.delete(self.previous_photo_name)
        return profile


class FavouriteGenresForm(forms.ModelForm):
    """Choose any number of favourite genres (FR-04). Sending none clears them.

    The checkbox field is called `favourite_genres`; each checked box sends one
    genre id. Unknown ids are rejected.
    """

    class Meta:
        model = Profile
        fields = ("favourite_genres",)
        widgets = {"favourite_genres": forms.CheckboxSelectMultiple}
        labels = {"favourite_genres": "Favourite genres"}
