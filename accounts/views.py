from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Avg
from django.shortcuts import redirect, resolve_url
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.generic import CreateView, TemplateView, UpdateView

from catalogue.models import Genre

from .forms import FavouriteGenresForm, ProfilePhotoForm, RegistrationForm
from .models import get_profile
from .validators import PHOTO_ACCEPT, PHOTO_HELP_TEXT

RECENT_RATINGS_ON_PROFILE = 5
RECENT_WATCHLIST_ON_PROFILE = 4


def safe_next_url(request, fallback):
    """The ?next= address if it points to this site, otherwise `fallback`.

    Checking it stops a link like ?next=https://evil.example from sending
    users to another website after they log in (an "open redirect").
    """
    next_url = request.POST.get("next") or request.GET.get("next")
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return next_url
    return resolve_url(fallback)


class RegisterView(CreateView):
    """Create an account, log the new user in and send them on."""

    form_class = RegistrationForm
    template_name = "accounts/register.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect(settings.LOGIN_REDIRECT_URL)
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        user = form.save()
        login(self.request, user)
        messages.success(self.request, f"Welcome to CineMind, {user.username}! Your account is ready.")
        return redirect(safe_next_url(self.request, settings.LOGIN_REDIRECT_URL))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["next"] = self.request.GET.get("next", "")
        return context


class LoginView(auth_views.LoginView):
    """Django's login view with our template and a welcome message.

    Django checks the password and rejects a ?next= that leaves the site.
    """

    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"Welcome back, {form.get_user().username}!")
        return response


class LogoutView(auth_views.LogoutView):
    """Log out. Only POST is accepted (a GET link could log people out by accident)."""

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        messages.info(request, "You have been logged out.")
        return response


class ProfileView(LoginRequiredMixin, TemplateView):
    """The signed-in viewer's dashboard: their photo, numbers, latest ratings and watchlist.

    GET shows the dashboard. POST (with the CSRF token) replaces or removes the
    logged-in user's own photo, then comes back here with a message. There is
    no way to name another user: the profile always belongs to request.user.
    """

    template_name = "accounts/profile.html"

    def post(self, request, *args, **kwargs):
        profile = get_profile(request.user)
        had_photo = bool(profile.photo)
        form = ProfilePhotoForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            removing = form.is_removal
            form.save()
            if removing and had_photo:
                messages.success(request, "Your profile photo was removed.")
            elif removing:
                messages.info(request, "You don’t have a profile photo yet.")
            else:
                messages.success(request, "Your profile photo was updated.")
        else:
            first_error = next(iter(form.errors.values()))[0]
            messages.error(request, first_error)
        return redirect("accounts:profile")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        profile = get_profile(user)
        ratings = user.ratings.all()
        watchlist = user.watchlist_entries.all()
        favourite_genres = list(profile.favourite_genres.all())
        context.update({
            "profile": profile,
            "favourite_genres": favourite_genres,
            "favourite_genre_ids": {genre.pk for genre in favourite_genres},
            "all_genres": Genre.objects.all(),
            "needs_favourite_genres": not favourite_genres,
            "photo_form": ProfilePhotoForm(instance=profile),
            "photo_accept": PHOTO_ACCEPT,
            "photo_help_text": PHOTO_HELP_TEXT,
            "rating_count": ratings.count(),
            "average_score": ratings.aggregate(average=Avg("score"))["average"],
            "watchlist_count": watchlist.count(),
            "recent_ratings": ratings.select_related("movie")[:RECENT_RATINGS_ON_PROFILE],
            "recent_watchlist": watchlist.select_related("movie")[:RECENT_WATCHLIST_ON_PROFILE],
        })
        return context


class FavouriteGenresView(LoginRequiredMixin, UpdateView):
    """Choose favourite genres. GET shows the checkboxes; POST saves them.

    The form can also be placed on the profile dashboard: it posts here and
    comes back to a safe `next` address (or the profile page) with a message.
    Only the logged-in user's own profile can be changed.
    """

    form_class = FavouriteGenresForm
    template_name = "accounts/favourite_genres.html"

    def get_object(self, queryset=None):
        return get_profile(self.request.user)

    def form_valid(self, form):
        profile = form.save()
        if profile.favourite_genres.exists():
            messages.success(self.request, "Your favourite genres were saved.")
        else:
            messages.info(self.request, "Your favourite genres were cleared.")
        return redirect(safe_next_url(self.request, "accounts:profile"))

    def form_invalid(self, form):
        messages.error(self.request, "Choose genres from the list.")
        return super().form_invalid(form)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["next"] = self.request.GET.get("next", "")
        return context
