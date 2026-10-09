from django.contrib.postgres.operations import UnaccentExtension
from django.db import migrations


class Migration(migrations.Migration):
    """Enable Postgres unaccent so restaurant/dish search ignores accents (FT-197)."""

    dependencies = [
        ('content', '0039_restaurantdish_excitement'),
    ]

    operations = [
        UnaccentExtension(),
    ]
