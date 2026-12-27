from django.conf import settings
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Profile


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_profile_for_new_user(sender, instance, created, **kwargs):
    """Give every new user a profile, however they were created
    (registration page, admin panel or createsuperuser)."""
    if created:
        Profile.objects.get_or_create(user=instance)


@receiver(post_delete, sender=Profile)
def delete_photo_file(sender, instance, **kwargs):
    """Remove the image file from storage when a profile (or its user) is deleted."""
    if instance.photo:
        instance.photo.delete(save=False)
