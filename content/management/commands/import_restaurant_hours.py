import time
from datetime import timedelta

import requests
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from content.models import ApiUsageLog, Restaurant, RestaurantOpeningPeriod
from content.utils.opening_hours import periods_from_google

PLACE_DETAILS_URL = 'https://places.googleapis.com/v1/places/{place_id}'


class Command(BaseCommand):
    help = (
        'Fetch weekly opening hours from Google Places for restaurants with a place ID. '
        'Skips pop-ups and restaurants whose hours were entered by hand.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Fetch and print hours without writing to the database',
        )
        parser.add_argument(
            '--stale-days',
            type=int,
            default=30,
            help='Refetch restaurants whose hours are older than this many days (default 30)',
        )
        parser.add_argument(
            '--limit',
            type=int,
            default=None,
            help='Fetch at most this many restaurants, to cap API cost',
        )
        parser.add_argument(
            '--city',
            action='append',
            default=None,
            help='Only fetch restaurants in this city, ignoring case. Repeat for several cities; '
                 'Google often stores a borough such as "Old Toronto" or "Scarborough" as the city.',
        )

    def _safe(self, s):
        enc = getattr(self.stdout, 'encoding', None) or 'ascii'
        return s.encode(enc, errors='replace').decode(enc)

    def _fetch_regular_hours(self, place_id, api_key):
        """Returns Google's regularOpeningHours object, or None when the place has no hours."""
        response = requests.get(
            PLACE_DETAILS_URL.format(place_id=place_id),
            headers={
                'X-Goog-Api-Key': api_key,
                # Asking only for hours keeps the call in the cheapest SKU that includes them
                'X-Goog-FieldMask': 'regularOpeningHours',
            },
            timeout=10,
        )
        ApiUsageLog.objects.create(endpoint='place_details')
        if response.status_code != 200:
            try:
                message = response.json().get('error', {}).get('message', '')
            except ValueError:
                message = ''
            raise RuntimeError(f'HTTP {response.status_code} {message}'.strip())
        return response.json().get('regularOpeningHours')

    def _save(self, restaurant, periods):
        with transaction.atomic():
            restaurant.opening_periods.all().delete()
            RestaurantOpeningPeriod.objects.bulk_create(
                RestaurantOpeningPeriod(restaurant=restaurant, opens_at=opens_at, closes_at=closes_at)
                for opens_at, closes_at in periods
            )
            # update() rather than save() so the model's geocoding and search signal don't run
            Restaurant.objects.filter(pk=restaurant.pk).update(
                hours_source=Restaurant.HOURS_SOURCE_GOOGLE,
                hours_fetched_at=timezone.now(),
            )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        api_key = getattr(settings, 'GOOGLE_MAPS_API_KEY', '')
        if not api_key:
            self.stdout.write(self.style.ERROR('GOOGLE_MAPS_API_KEY is not configured.'))
            return

        if dry_run:
            self.stdout.write(self.style.WARNING('DRY RUN - no records will be updated\n'))

        stale_before = timezone.now() - timedelta(days=options['stale_days'])
        restaurants = (
            Restaurant.objects
            .exclude(google_place_id='')
            .exclude(is_pop_up=True)
            .exclude(hours_source=Restaurant.HOURS_SOURCE_MANUAL)
            .filter(Q(hours_fetched_at__isnull=True) | Q(hours_fetched_at__lt=stale_before))
            # Want to Go before Been, then never-fetched, then oldest, so --limit spends calls
            # where they matter most
            .order_by('visited', F('hours_fetched_at').asc(nulls_first=True), 'name')
        )
        if options['city']:
            in_cities = Q()
            for city in options['city']:
                in_cities |= Q(city__iexact=city.strip())
            restaurants = restaurants.filter(in_cities)
        if options['limit'] is not None:
            restaurants = restaurants[:options['limit']]
        restaurants = list(restaurants)
        self.stdout.write(f'Fetching hours for {len(restaurants)} restaurants.\n')

        updated = 0
        no_hours = 0
        errored = 0

        for restaurant in restaurants:
            label = self._safe(str(restaurant))
            try:
                regular_hours = self._fetch_regular_hours(restaurant.google_place_id, api_key)
                periods = periods_from_google(regular_hours)
            except Exception as e:
                self.stdout.write(self.style.WARNING(f'  [error] {label} - {e}'))
                errored += 1
                continue

            if not dry_run:
                self._save(restaurant, periods)

            if periods:
                summary = '; '.join((regular_hours or {}).get('weekdayDescriptions') or [])
                self.stdout.write(f'  [{"dry" if dry_run else "updated"}] {label} - {len(periods)} periods {self._safe(summary)}')
                updated += 1
            else:
                self.stdout.write(f'  [no hours] {label}')
                no_hours += 1

            # Stay well within the Places API QPS limit
            time.sleep(0.2)

        verb = 'would update' if dry_run else 'updated'
        self.stdout.write(self.style.SUCCESS(
            f'\nDone: {updated} {verb}, {no_hours} with no hours on Google, {errored} errored.'
        ))
