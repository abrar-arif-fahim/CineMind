from django.contrib import admin
from django.utils.html import format_html

from .models import Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "has_photo", "updated_at")
    search_fields = ("user__username", "user__email")
    readonly_fields = ("user", "photo_preview", "updated_at")
    fields = ("user", "photo", "photo_preview", "updated_at")
    list_select_related = ("user",)

    @admin.display(boolean=True, description="Photo")
    def has_photo(self, obj):
        return bool(obj.photo)

    @admin.display(description="Preview")
    def photo_preview(self, obj):
        if not obj.photo:
            return "No photo"
        return format_html('<img src="{}" alt="" style="max-height: 160px; border-radius: 50%;">', obj.photo.url)

    def has_add_permission(self, request):
        return False  # profiles are created automatically with each user
