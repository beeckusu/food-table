import unicodedata
from datetime import datetime

from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView
from django.conf import settings
from django.urls import reverse
from django.db.utils import ProgrammingError
from django.contrib.postgres.lookups import Unaccent
from django.db.models import Avg, Count, F, Max, Min, Q, Value
from django.db.models.functions import Lower, Trim
from content.models import Restaurant, RestaurantDish
from content.utils.opening_hours import DAY_NAMES, MINUTES_PER_DAY, minute_of_week, restaurants_open_during
from content.utils.search import build_prefix_search_query


def _filter_by_search(qs, query):
    """
    Narrow a Restaurant queryset to those matching a free-text query.
    Combines full-text prefix matching with accent-insensitive ILIKE on
    name/city/street address, so partial fragments and accent variants
    ("cafe" vs "Café") aren't hidden by a partial full-text hit.
    """
    text_match = (
        Q(name__unaccent__icontains=query)
        | Q(city__unaccent__icontains=query)
        | Q(street_address__unaccent__icontains=query)
    )
    search_query = build_prefix_search_query(query)
    if search_query is not None:
        try:
            matched_ids = list(qs.filter(search_vector=search_query).values_list('pk', flat=True))
        except ProgrammingError:
            matched_ids = []
        if matched_ids:
            return qs.filter(Q(pk__in=matched_ids) | text_match)
    return qs.filter(text_match)


LOCATION_FIELDS = ('country', 'city')


def _location_key(expression):
    """Normalized form of a city/country so "Montréal", "montreal " and "MONTREAL" compare equal."""
    return Lower(Unaccent(Trim(expression)))


def _filter_by_location(qs, field, value):
    return qs.alias(location_key=_location_key(field)).filter(location_key=_location_key(Value(value)))


def _location_options(qs, field, selected):
    """
    One option per distinct value of `field` in qs, collapsing case, accent
    and whitespace variants into a single entry.
    """
    options = list(
        qs.exclude(**{field: ''})
        .annotate(key=_location_key(field))
        .values('key')
        .annotate(label=Min(Trim(field)), count=Count('pk'))
        .order_by('key')
    )
    # Python-side approximation of _location_key so ?city=montreal selects "Montréal"
    selected_key = ''.join(
        c for c in unicodedata.normalize('NFKD', selected) if not unicodedata.combining(c)
    ).lower()
    for option in options:
        option['selected'] = bool(selected) and option['key'] == selected_key
    return options


OPEN_FIELDS = ('open_day', 'open_time')


def _open_window(params):
    """
    The stretch of the week the "open on <day> at <time>" filter asks about, as a
    (start, end) pair of minutes into the week, or None when no valid day is chosen.
    A day with no time means open at any point that day; a time with no day is ignored.
    """
    day = params.get('open_day', '').strip()
    if day not in {str(weekday) for weekday in range(len(DAY_NAMES))}:
        return None
    weekday = int(day)
    try:
        when = datetime.strptime(params.get('open_time', '').strip(), '%H:%M')
    except ValueError:
        return weekday * MINUTES_PER_DAY, (weekday + 1) * MINUTES_PER_DAY
    minute = minute_of_week(weekday, when.hour, when.minute)
    return minute, minute + 1


def _apply_filters(qs, params, exclude=()):
    """
    Apply the visited/search/location/opening-hours filters from the request's GET
    params, skipping any location or opening-hours fields named in `exclude`.
    """
    visited_param = params.get('visited')
    if visited_param == '1':
        qs = qs.filter(visited=True)
    elif visited_param == '0':
        qs = qs.filter(visited=False)
    query = params.get('q', '').strip()
    if query:
        qs = _filter_by_search(qs, query)
    for field in LOCATION_FIELDS:
        value = params.get(field, '').strip()
        if value and field not in exclude:
            qs = _filter_by_location(qs, field, value)
    window = None if 'open_day' in exclude else _open_window(params)
    if window:
        # A subquery rather than a join, so matching more than one opening period can't
        # repeat dish rows under the excitement annotations
        open_ids = restaurants_open_during(Restaurant.objects.all(), *window).values('pk')
        qs = qs.filter(pk__in=open_ids)
    return qs


def _query_without(params, *keys):
    """Current query string minus the given keys (and page), for building filter links."""
    remaining = params.copy()
    for key in (*keys, 'page'):
        remaining.pop(key, None)
    return remaining.urlencode()


class RestaurantListView(LoginRequiredMixin, ListView):
    model = Restaurant
    template_name = 'restaurant/list.html'
    context_object_name = 'restaurants'
    paginate_by = 50

    def get_queryset(self):
        # Excitement only counts dishes still on the wishlist (anticipated)
        anticipated = Q(dishes__status=RestaurantDish.STATUS_WISHLIST)
        qs = Restaurant.objects.prefetch_related('dishes').annotate(
            max_excitement=Max('dishes__excitement', filter=anticipated),
            avg_excitement=Avg('dishes__excitement', filter=anticipated),
        )
        qs = _apply_filters(qs, self.request.GET)
        sort = self.request.GET.get('sort')
        if sort == 'name':
            qs = qs.order_by('name')
        elif sort == 'excitement_max':
            # Ties broken by average, then newest; unrated restaurants last
            qs = qs.order_by(
                F('max_excitement').desc(nulls_last=True),
                F('avg_excitement').desc(nulls_last=True),
                '-created_at',
            )
        elif sort == 'excitement_avg':
            qs = qs.order_by(
                F('avg_excitement').desc(nulls_last=True),
                F('max_excitement').desc(nulls_last=True),
                '-created_at',
            )
        else:
            qs = qs.order_by('-created_at')
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        visited_param = self.request.GET.get('visited', '')
        sort_param = self.request.GET.get('sort', '')
        query = self.request.GET.get('q', '').strip()
        city = self.request.GET.get('city', '').strip()
        country = self.request.GET.get('country', '').strip()
        context['visited_filter'] = visited_param
        context['sort'] = sort_param
        context['query'] = query
        context['city_filter'] = city
        context['country_filter'] = country
        params = self.request.GET
        # Options follow the current tab/search; cities also narrow to the chosen country
        context['country_options'] = _location_options(
            _apply_filters(Restaurant.objects.all(), params, exclude=LOCATION_FIELDS), 'country', country
        )
        context['city_options'] = _location_options(
            _apply_filters(Restaurant.objects.all(), params, exclude=('city',)), 'city', city
        )
        context['tab_query'] = _query_without(params, 'visited')
        context['sort_query'] = _query_without(params, 'sort')
        context['clear_query'] = _query_without(params, 'q')
        context['page_query'] = _query_without(params)
        context['day_options'] = list(enumerate(DAY_NAMES))
        context['open_day'] = params.get('open_day', '').strip()
        context['open_time'] = params.get('open_time', '').strip()
        context['open_filter_active'] = _open_window(params) is not None
        context['open_clear_query'] = _query_without(params, *OPEN_FIELDS)
        if context['open_filter_active']:
            # Restaurants with no hours can't match, so say how many the filter hid that way
            context['without_hours_count'] = _apply_filters(
                Restaurant.objects.filter(opening_periods__isnull=True), params, exclude=OPEN_FIELDS
            ).count()
        context['total_count'] = Restaurant.objects.count()
        context['visited_count'] = Restaurant.objects.filter(visited=True).count()
        context['wishlist_count'] = Restaurant.objects.filter(visited=False).count()

        map_qs = _apply_filters(
            Restaurant.objects.exclude(latitude=None).exclude(longitude=None), self.request.GET
        )
        if sort_param == 'name':
            map_qs = map_qs.order_by('name')
        else:
            map_qs = map_qs.order_by('-created_at')

        context['map_restaurants'] = [
            {
                'name': r.name,
                'lat': r.latitude,
                'lng': r.longitude,
                'visited': r.visited,
                'url': reverse('content:restaurant_detail', args=[r.pk]),
                'city': r.city,
                'country': r.country,
            }
            for r in map_qs
        ]
        context['google_maps_api_key'] = getattr(settings, 'GOOGLE_MAPS_API_KEY', '')
        return context
