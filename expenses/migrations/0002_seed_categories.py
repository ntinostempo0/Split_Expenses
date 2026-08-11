from django.db import migrations

DEFAULT_CATEGORIES = [
    ('Food & Drink', '🍔'),
    ('Groceries', '🛒'),
    ('Rent', '🏠'),
    ('Utilities', '💡'),
    ('Transport', '🚗'),
    ('Travel', '✈️'),
    ('Entertainment', '🎬'),
    ('Shopping', '🛍️'),
    ('Health', '💊'),
    ('Other', '💸'),
]


def seed_categories(apps, schema_editor):
    Category = apps.get_model('expenses', 'Category')
    for name, icon in DEFAULT_CATEGORIES:
        Category.objects.get_or_create(name=name, defaults={'icon': icon})


def remove_categories(apps, schema_editor):
    Category = apps.get_model('expenses', 'Category')
    Category.objects.filter(name__in=[n for n, _ in DEFAULT_CATEGORIES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('expenses', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_categories, remove_categories),
    ]
