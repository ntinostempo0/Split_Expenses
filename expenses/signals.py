from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Profile

User = get_user_model()

MEMBERS_GROUP_NAME = 'Friends'
MANAGERS_GROUP_NAME = 'Managers'


@receiver(post_save, sender=User)
def create_profile_and_assign_default_group(sender, instance, created, **kwargs):
    """
    Whenever a new user account is created (always by an admin - there is
    no public signup) automatically:
      1. Give them a Profile row.
      2. Put them in the built-in "Friends" auth Group so permissions
         can be managed centrally from /admin/ if desired.
    """
    if created:
        Profile.objects.get_or_create(user=instance)
        friends_group, _ = Group.objects.get_or_create(name=MEMBERS_GROUP_NAME)
        instance.groups.add(friends_group)
