import unicodedata

from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import ListView
from django.conf import settings
from django.urls import reverse
from django.db.utils import ProgrammingError
from django.contrib.postgres.lookups import Unaccent
from django.db.models import Avg, Count, F, Max, Min, Q, Value
from django.db.models.functions import Lower, Trim
from content.models import Restaurant, RestaurantDish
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


def _apply_filters(qs, params, exclude=()):
    """
    Apply the visited/search/location filters from the request's GET params,
    skipping any location fields named in `exclude`.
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
