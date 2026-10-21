from django.contrib.postgres.operations import TrigramExtension
from django.db import migrations


class Migration(migrations.Migration):
    """Enable Postgres pg_trgm for encyclopedia link suggestions (TrigramSimilarity)."""

    dependencies = [
        ('content', '0040_unaccent_extension'),
    ]

    operations = [
        TrigramExtension(),
    ]
