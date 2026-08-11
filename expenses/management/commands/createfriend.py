import getpass

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from expenses.models import Profile

User = get_user_model()


class Command(BaseCommand):
    help = (
        'Creates a new user account for a friend. There is no public signup '
        'page in this app on purpose - only an admin running this command '
        '(or using /admin/) can create accounts.'
    )

    def add_arguments(self, parser):
        parser.add_argument('username', type=str)
        parser.add_argument('--email', type=str, default='')
        parser.add_argument('--nickname', type=str, default='')
        parser.add_argument('--staff', action='store_true', help='Grant Django admin/staff access.')

    def handle(self, *args, **options):
        username = options['username']
        if User.objects.filter(username=username).exists():
            raise CommandError(f'A user named "{username}" already exists.')

        password = getpass.getpass('Password for new friend account: ')
        password_confirm = getpass.getpass('Confirm password: ')
        if password != password_confirm:
            raise CommandError('Passwords did not match.')

        user = User.objects.create_user(
            username=username, email=options['email'], password=password,
            is_staff=options['staff'],
        )
        Profile.objects.filter(user=user).update(nickname=options['nickname'])

        self.stdout.write(self.style.SUCCESS(f'Created account "{username}".'))
