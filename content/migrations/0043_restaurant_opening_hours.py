import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('content', '0042_visitplan'),
    ]

    operations = [
        migrations.AddField(
            model_name='restaurant',
            name='hours_source',
            field=models.CharField(blank=True, choices=[('google', 'Google Places'), ('manual', 'Entered by hand')], default='', help_text='Where the opening hours came from. Hand-entered hours are never overwritten by an import.', max_length=10),
        ),
        migrations.AddField(
            model_name='restaurant',
            name='hours_fetched_at',
            field=models.DateTimeField(blank=True, help_text='When hours were last fetched from Google, whether or not Google had any.', null=True),
        ),
        migrations.CreateModel(
            name='RestaurantOpeningPeriod',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('opens_at', models.PositiveIntegerField()),
                ('closes_at', models.PositiveIntegerField()),
                ('restaurant', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='opening_periods', to='content.restaurant')),
            ],
            options={
                'ordering': ['restaurant', 'opens_at'],
                'indexes': [models.Index(fields=['opens_at', 'closes_at'], name='content_openperiod_span_idx')],
                'constraints': [
                    models.CheckConstraint(condition=models.Q(opens_at__lt=10080), name='content_openperiod_opens_within_week'),
                    models.CheckConstraint(
                        condition=models.Q(closes_at__gt=models.F('opens_at')) & models.Q(closes_at__lte=models.F('opens_at') + 10080),
                        name='content_openperiod_closes_after_opens',
                    ),
                ],
            },
        ),
    ]
