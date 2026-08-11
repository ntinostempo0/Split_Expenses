from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand

from expenses.models import Expense, FriendGroup, Settlement


class Command(BaseCommand):
    help = 'Creates the default authorization groups: "Friends" (regular members) and "Managers" (can manage all groups/expenses via admin).'

    def handle(self, *args, **options):
        friends, created_f = Group.objects.get_or_create(name='Friends')
        managers, created_m = Group.objects.get_or_create(name='Managers')

        # Managers get full CRUD on the core models via the admin site.
        model_classes = [FriendGroup, Expense, Settlement]
        perms = []
        for model in model_classes:
            ct = ContentType.objects.get_for_model(model)
            perms.extend(Permission.objects.filter(content_type=ct))
        managers.permissions.set(perms)

        # Friends (regular members) get no special Django admin permissions;
        # all of their capability comes from the app's own group-membership
        # checks (Membership.is_group_admin) enforced in views.py.
        self.stdout.write(self.style.SUCCESS(
            f'Groups ready: "Friends" ({"created" if created_f else "already existed"}), '
            f'"Managers" ({"created" if created_m else "already existed"}) with {len(perms)} permissions.'
        ))
