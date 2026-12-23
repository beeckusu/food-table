from datetime import datetime, time, timedelta
from io import StringIO
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from content.forms import OpeningPeriodForm
from content.models import ApiUsageLog, Restaurant, RestaurantOpeningPeriod
from content.utils.opening_hours import (
    MINUTES_PER_WEEK,
    minute_of_week,
    period_from_day_and_times,
    periods_from_google,
    restaurants_open_at,
    restaurants_open_during,
    split_minute_of_week,
    weekly_hours,
)

MON, TUE, FRI, SAT, SUN = 0, 1, 4, 5, 6

# Google numbers days 0 = Sunday
G_SUN, G_MON, G_TUE, G_FRI, G_SAT = 0, 1, 2, 5, 6

# 2026-12-21 is a Monday
MONDAY = datetime(2026, 12, 21)


def _at(weekday, hour, minute=0):
    return MONDAY + timedelta(days=weekday, hours=hour, minutes=minute)


def _restaurant(name, **kwargs):
    # is_pop_up skips geocoding on save
    r = Restaurant.objects.create(name=name, is_pop_up=True, **kwargs)
    Restaurant.objects.filter(pk=r.pk).update(is_pop_up=False)
    r.refresh_from_db()
    return r


def _period(restaurant, weekday, opens, closes):
    opens_at, closes_at = period_from_day_and_times(weekday, opens, closes)
    return RestaurantOpeningPeriod.objects.create(restaurant=restaurant, opens_at=opens_at, closes_at=closes_at)


class MinuteOfWeekTest(SimpleTestCase):
    def test_round_trips(self):
        self.assertEqual(minute_of_week(MON, 0), 0)
        self.assertEqual(minute_of_week(SUN, 23, 59), MINUTES_PER_WEEK - 1)
        self.assertEqual(split_minute_of_week(minute_of_week(FRI, 17, 30)), (FRI, 17, 30))

    def test_split_wraps_past_end_of_week(self):
        self.assertEqual(split_minute_of_week(MINUTES_PER_WEEK + 120), (MON, 2, 0))

    def test_period_closing_after_midnight_ends_next_day(self):
        opens_at, closes_at = period_from_day_and_times(FRI, time(22), time(2))
        self.assertEqual(split_minute_of_week(closes_at), (SAT, 2, 0))
        self.assertGreater(closes_at, opens_at)

    def test_sunday_overnight_runs_past_end_of_week(self):
        _, closes_at = period_from_day_and_times(SUN, time(22), time(2))
        self.assertEqual(closes_at, MINUTES_PER_WEEK + 120)

    def test_same_open_and_close_is_a_full_day(self):
        opens_at, closes_at = period_from_day_and_times(TUE, time(0), time(0))
        self.assertEqual(closes_at - opens_at, 24 * 60)


class PeriodsFromGoogleTest(SimpleTestCase):
    def test_converts_sunday_first_days_to_monday_first(self):
        periods = periods_from_google({'periods': [
            {'open': {'day': G_MON, 'hour': 11, 'minute': 30}, 'close': {'day': G_MON, 'hour': 21}},
            {'open': {'day': G_SUN, 'hour': 10}, 'close': {'day': G_SUN, 'hour': 15}},
        ]})
        self.assertEqual(periods, [
            (minute_of_week(MON, 11, 30), minute_of_week(MON, 21)),
            (minute_of_week(SUN, 10), minute_of_week(SUN, 15)),
        ])

    def test_missing_fields_mean_zero(self):
        # The API leaves out zero values: Sunday midnight arrives as an empty object
        periods = periods_from_google({'periods': [{'open': {}, 'close': {'day': G_SUN, 'hour': 6}}]})
        self.assertEqual(periods, [(minute_of_week(SUN, 0), minute_of_week(SUN, 6))])

    def test_saturday_overnight(self):
        periods = periods_from_google({'periods': [
            {'open': {'day': G_SAT, 'hour': 22}, 'close': {'day': G_SUN, 'hour': 2}},
        ]})
        self.assertEqual(periods, [(minute_of_week(SAT, 22), minute_of_week(SUN, 2))])

    def test_sunday_overnight_runs_past_end_of_week(self):
        periods = periods_from_google({'periods': [
            {'open': {'day': G_SUN, 'hour': 22}, 'close': {'day': G_MON, 'hour': 2}},
        ]})
        self.assertEqual(periods, [(minute_of_week(SUN, 22), MINUTES_PER_WEEK + 120)])

    def test_no_close_means_open_all_week(self):
        periods = periods_from_google({'periods': [{'open': {'day': G_SUN, 'hour': 0, 'minute': 0}}]})
        self.assertEqual(periods, [(minute_of_week(SUN, 0), minute_of_week(SUN, 0) + MINUTES_PER_WEEK)])

    def test_no_hours(self):
        self.assertEqual(periods_from_google(None), [])
        self.assertEqual(periods_from_google({}), [])


class RestaurantsOpenAtTest(TestCase):
    def setUp(self):
        self.lunch = _restaurant('Lunch Spot')
        for day in (MON, TUE, FRI):
            _period(self.lunch, day, time(11), time(15))
        self.late = _restaurant('Late Night')
        _period(self.late, FRI, time(22), time(2))
        _period(self.late, SUN, time(22), time(3))
        self.unknown = _restaurant('No Hours')

    def _open(self, when):
        return set(restaurants_open_at(Restaurant.objects.all(), when).values_list('name', flat=True))

    def test_open_during_period(self):
        self.assertEqual(self._open(_at(TUE, 12)), {'Lunch Spot'})

    def test_closing_minute_is_closed(self):
        self.assertEqual(self._open(_at(TUE, 15)), set())
        self.assertEqual(self._open(_at(TUE, 11)), {'Lunch Spot'})

    def test_closed_day(self):
        self.assertEqual(self._open(_at(SAT, 12)), set())

    def test_overnight_into_saturday(self):
        self.assertEqual(self._open(_at(SAT, 1, 30)), {'Late Night'})

    def test_overnight_from_sunday_into_monday(self):
        self.assertEqual(self._open(_at(MON, 2)), {'Late Night'})
        self.assertEqual(self._open(_at(SUN, 23)), {'Late Night'})

    def test_restaurant_with_two_matching_periods_appears_once(self):
        _period(self.lunch, TUE, time(10), time(13))
        names = list(restaurants_open_at(Restaurant.objects.all(), _at(TUE, 12)).values_list('name', flat=True))
        self.assertEqual(names, ['Lunch Spot'])


class RestaurantsOpenDuringTest(TestCase):
    def test_any_time_on_a_day(self):
        lunch = _restaurant('Lunch Spot')
        _period(lunch, TUE, time(11), time(15))
        late = _restaurant('Late Night')
        _period(late, SUN, time(22), time(3))

        def open_on(weekday):
            start = minute_of_week(weekday, 0)
            names = restaurants_open_during(Restaurant.objects.all(), start, start + 24 * 60)
            return set(names.values_list('name', flat=True))

        self.assertEqual(open_on(TUE), {'Lunch Spot'})
        self.assertEqual(open_on(SAT), set())
        # The Sunday overnight period counts for both Sunday and the Monday it runs into
        self.assertEqual(open_on(SUN), {'Late Night'})
        self.assertEqual(open_on(MON), {'Late Night'})


class WeeklyHoursTest(SimpleTestCase):
    def _hours(self, *periods):
        return {day['day']: day['hours'] for day in weekly_hours(periods)}

    def test_days_in_order_with_closed_days_empty(self):
        days = weekly_hours([period_from_day_and_times(TUE, time(11, 30), time(14))])
        self.assertEqual([d['day'] for d in days][:2], ['Monday', 'Tuesday'])
        self.assertEqual(days[0]['hours'], [])
        self.assertEqual(days[1]['hours'], ['11:30–14:00'])

    def test_two_periods_in_a_day_sorted(self):
        hours = self._hours(
            period_from_day_and_times(FRI, time(17), time(22)),
            period_from_day_and_times(FRI, time(11), time(14)),
        )
        self.assertEqual(hours['Friday'], ['11:00–14:00', '17:00–22:00'])

    def test_overnight_listed_under_opening_day(self):
        hours = self._hours(period_from_day_and_times(SUN, time(22), time(2)))
        self.assertEqual(hours['Sunday'], ['22:00–02:00'])
        self.assertEqual(hours['Monday'], [])

    def test_midnight_to_midnight_is_open_24_hours(self):
        hours = self._hours(period_from_day_and_times(TUE, time(0), time(0)))
        self.assertEqual(hours['Tuesday'], ['Open 24 hours'])

    def test_open_all_week(self):
        periods = periods_from_google({'periods': [{'open': {'day': G_SUN}}]})
        self.assertEqual(set(map(tuple, self._hours(*periods).values())), {('Open 24 hours',)})

    def test_period_longer_than_a_day_is_cut_at_midnight(self):
        hours = self._hours((minute_of_week(FRI, 8), minute_of_week(SUN, 22)))
        self.assertEqual(hours['Friday'], ['from 08:00'])
        self.assertEqual(hours['Saturday'], ['Open 24 hours'])
        self.assertEqual(hours['Sunday'], ['until 22:00'])


@override_settings(GOOGLE_MAPS_API_KEY='')
class RestaurantPagesHoursTest(TestCase):
    def setUp(self):
        User.objects.create_user('viewer', password='pw')
        self.client.login(username='viewer', password='pw')
        self.lunch = _restaurant('Lunch Spot')
        _period(self.lunch, TUE, time(11), time(15))
        self.late = _restaurant('Late Night')
        _period(self.late, SUN, time(22), time(3))
        _restaurant('No Hours')

    def _names(self, **params):
        response = self.client.get(reverse('content:restaurant_list'), params)
        return response, {r.name for r in response.context['restaurants']}

    def test_filter_by_day_and_time(self):
        _, names = self._names(open_day=str(TUE), open_time='12:30')
        self.assertEqual(names, {'Lunch Spot'})

    def test_filter_by_time_after_midnight_finds_previous_night(self):
        _, names = self._names(open_day=str(MON), open_time='02:00')
        self.assertEqual(names, {'Late Night'})

    def test_filter_by_day_only(self):
        _, names = self._names(open_day=str(MON))
        self.assertEqual(names, {'Late Night'})

    def test_time_without_day_does_not_filter(self):
        response, names = self._names(open_time='12:30')
        self.assertEqual(names, {'Lunch Spot', 'Late Night', 'No Hours'})
        self.assertFalse(response.context['open_filter_active'])

    def test_filter_reports_restaurants_without_hours(self):
        response, _ = self._names(open_day=str(TUE), open_time='12:30')
        self.assertEqual(response.context['without_hours_count'], 1)
        self.assertContains(response, '1 restaurant with no hours recorded not shown')

    def test_filter_combines_with_excitement_sort(self):
        # Two matching periods must not change the excitement averages or repeat the restaurant
        _period(self.lunch, TUE, time(12), time(13))
        _, names = self._names(open_day=str(TUE), open_time='12:30', sort='excitement_avg')
        self.assertEqual(names, {'Lunch Spot'})

    def test_detail_page_shows_hours(self):
        response = self.client.get(reverse('content:restaurant_detail', args=[self.late.pk]))
        self.assertContains(response, '22:00–03:00')
        self.assertEqual(response.context['opening_hours'][6]['hours'], ['22:00–03:00'])

    def test_detail_page_without_hours_has_no_hours_card(self):
        response = self.client.get(reverse('content:restaurant_detail', args=[self.lunch.pk]))
        self.assertContains(response, 'bi-clock')
        no_hours = Restaurant.objects.get(name='No Hours')
        response = self.client.get(reverse('content:restaurant_detail', args=[no_hours.pk]))
        self.assertIsNone(response.context['opening_hours'])
        self.assertNotContains(response, 'bi-clock')


def _google_response(status=200, body=None):
    response = MagicMock(status_code=status)
    response.json.return_value = body if body is not None else {}
    return response


WEEKDAY_LUNCH = {'regularOpeningHours': {
    'periods': [{'open': {'day': G_TUE, 'hour': 11}, 'close': {'day': G_TUE, 'hour': 15}}],
    'weekdayDescriptions': ['Tuesday: 11:00 AM – 3:00 PM'],
}}


@override_settings(GOOGLE_MAPS_API_KEY='test-key')
@patch('content.management.commands.import_restaurant_hours.time.sleep')
@patch('content.management.commands.import_restaurant_hours.requests.get')
class ImportRestaurantHoursCommandTest(TestCase):
    def _run(self, *args):
        out = StringIO()
        call_command('import_restaurant_hours', *args, stdout=out)
        return out.getvalue()

    def test_imports_hours_and_marks_source(self, mock_get, _sleep):
        r = _restaurant('Noodles', google_place_id='abc')
        mock_get.return_value = _google_response(body=WEEKDAY_LUNCH)

        self._run()

        self.assertEqual(mock_get.call_args.args[0], 'https://places.googleapis.com/v1/places/abc')
        self.assertEqual(mock_get.call_args.kwargs['headers']['X-Goog-FieldMask'], 'regularOpeningHours')
        r.refresh_from_db()
        self.assertEqual(r.hours_source, Restaurant.HOURS_SOURCE_GOOGLE)
        self.assertIsNotNone(r.hours_fetched_at)
        self.assertEqual(
            list(r.opening_periods.values_list('opens_at', 'closes_at')),
            [(minute_of_week(TUE, 11), minute_of_week(TUE, 15))],
        )
        self.assertEqual(ApiUsageLog.objects.filter(endpoint='place_details').count(), 1)

    def test_replaces_previous_google_hours(self, mock_get, _sleep):
        r = _restaurant('Noodles', google_place_id='abc', hours_source=Restaurant.HOURS_SOURCE_GOOGLE)
        _period(r, SAT, time(9), time(10))
        mock_get.return_value = _google_response(body=WEEKDAY_LUNCH)

        self._run()

        self.assertEqual(r.opening_periods.count(), 1)

    def test_no_hours_on_google_clears_periods_and_records_fetch(self, mock_get, _sleep):
        r = _restaurant('Noodles', google_place_id='abc', hours_source=Restaurant.HOURS_SOURCE_GOOGLE)
        _period(r, SAT, time(9), time(10))
        mock_get.return_value = _google_response(body={})

        output = self._run()

        self.assertIn('[no hours]', output)
        r.refresh_from_db()
        self.assertEqual(r.opening_periods.count(), 0)
        self.assertIsNotNone(r.hours_fetched_at)

    def test_city_limits_import_to_the_named_cities(self, mock_get, _sleep):
        _restaurant('Downtown', google_place_id='d', city='Old Toronto')
        _restaurant('East', google_place_id='e', city='Scarborough')
        _restaurant('Elsewhere', google_place_id='x', city='Markham')
        mock_get.return_value = _google_response(body=WEEKDAY_LUNCH)

        self._run('--city', 'old toronto', '--city', 'Scarborough')

        fetched = {call.args[0].rsplit('/', 1)[-1] for call in mock_get.call_args_list}
        self.assertEqual(fetched, {'d', 'e'})

    def test_fetches_want_to_go_before_been(self, mock_get, _sleep):
        _restaurant('A Been', google_place_id='been', visited=True)
        _restaurant('B Want to Go', google_place_id='want', hours_fetched_at=timezone.now() - timedelta(days=90))
        mock_get.return_value = _google_response(body=WEEKDAY_LUNCH)

        self._run()

        fetched = [call.args[0].rsplit('/', 1)[-1] for call in mock_get.call_args_list]
        self.assertEqual(fetched, ['want', 'been'])

    def test_skips_manual_pop_up_missing_place_id_and_fresh(self, mock_get, _sleep):
        _restaurant('Manual', google_place_id='m', hours_source=Restaurant.HOURS_SOURCE_MANUAL)
        Restaurant.objects.create(name='Pop', is_pop_up=True, google_place_id='p')
        _restaurant('No Place ID')
        _restaurant('Fresh', google_place_id='f', hours_fetched_at=timezone.now())

        self._run()

        mock_get.assert_not_called()

    def test_refetches_stale(self, mock_get, _sleep):
        _restaurant('Stale', google_place_id='s', hours_fetched_at=timezone.now() - timedelta(days=31))
        mock_get.return_value = _google_response(body=WEEKDAY_LUNCH)

        self._run()

        mock_get.assert_called_once()

    def test_limit_takes_never_fetched_first(self, mock_get, _sleep):
        _restaurant('A Stale', google_place_id='old', hours_fetched_at=timezone.now() - timedelta(days=60))
        _restaurant('B New', google_place_id='new')
        mock_get.return_value = _google_response(body=WEEKDAY_LUNCH)

        self._run('--limit', '1')

        self.assertEqual(mock_get.call_args.args[0], 'https://places.googleapis.com/v1/places/new')

    def test_dry_run_writes_nothing_but_logs_the_call(self, mock_get, _sleep):
        r = _restaurant('Noodles', google_place_id='abc')
        mock_get.return_value = _google_response(body=WEEKDAY_LUNCH)

        self._run('--dry-run')

        r.refresh_from_db()
        self.assertEqual(r.opening_periods.count(), 0)
        self.assertIsNone(r.hours_fetched_at)
        self.assertEqual(ApiUsageLog.objects.filter(endpoint='place_details').count(), 1)

    def test_error_leaves_restaurant_untouched(self, mock_get, _sleep):
        r = _restaurant('Gone', google_place_id='stale')
        mock_get.return_value = _google_response(status=404, body={'error': {'message': 'Not found'}})

        output = self._run()

        self.assertIn('[error]', output)
        self.assertIn('404', output)
        r.refresh_from_db()
        self.assertIsNone(r.hours_fetched_at)

    @override_settings(GOOGLE_MAPS_API_KEY='')
    def test_requires_api_key(self, mock_get, _sleep):
        _restaurant('Noodles', google_place_id='abc')

        output = self._run()

        self.assertIn('GOOGLE_MAPS_API_KEY', output)
        mock_get.assert_not_called()


class OpeningPeriodFormTest(TestCase):
    def setUp(self):
        self.restaurant = _restaurant('Noodles')

    def test_overnight_entry_is_stored_as_one_period(self):
        form = OpeningPeriodForm(data={'day': SUN, 'opens': '22:00', 'closes': '02:00'})
        self.assertTrue(form.is_valid(), form.errors)
        form.instance.restaurant = self.restaurant
        period = form.save()
        self.assertEqual((period.opens_at, period.closes_at), (minute_of_week(SUN, 22), MINUTES_PER_WEEK + 120))

    def test_existing_period_shows_day_and_times(self):
        period = _period(self.restaurant, FRI, time(22), time(2))
        form = OpeningPeriodForm(instance=period)
        self.assertEqual(form.initial['day'], FRI)
        self.assertEqual(form.initial['opens'], time(22))
        self.assertEqual(form.initial['closes'], time(2))


@override_settings(GOOGLE_MAPS_API_KEY='')  # saving the restaurant would otherwise geocode it
class RestaurantAdminHoursTest(TestCase):
    def test_editing_hours_in_admin_marks_them_manual(self):
        User.objects.create_superuser('admin', password='pw')
        self.client.login(username='admin', password='pw')
        r = _restaurant('Noodles', google_place_id='abc', hours_source=Restaurant.HOURS_SOURCE_GOOGLE)

        url = f'/admin/content/restaurant/{r.pk}/change/'
        page = self.client.get(url)
        data = {}
        for formset in page.context['inline_admin_formsets']:
            prefix = formset.formset.prefix
            data[f'{prefix}-TOTAL_FORMS'] = '0'
            data[f'{prefix}-INITIAL_FORMS'] = '0'
        periods_prefix = next(
            f.formset.prefix for f in page.context['inline_admin_formsets']
            if f.formset.model is RestaurantOpeningPeriod
        )
        data.update({
            'name': r.name, 'google_place_id': 'abc', 'hours_source': Restaurant.HOURS_SOURCE_GOOGLE,
            f'{periods_prefix}-TOTAL_FORMS': '1',
            f'{periods_prefix}-0-day': str(TUE),
            f'{periods_prefix}-0-opens': '11:00',
            f'{periods_prefix}-0-closes': '15:00',
        })

        response = self.client.post(url, data)

        self.assertEqual(response.status_code, 302)
        r.refresh_from_db()
        self.assertEqual(r.hours_source, Restaurant.HOURS_SOURCE_MANUAL)
        self.assertEqual(r.opening_periods.count(), 1)
