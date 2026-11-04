import json
from datetime import date
from urllib.parse import urlencode

from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import Avg, Count, IntegerField, Max, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import DetailView, ListView

from content.models import Restaurant, RestaurantDish, Review, ReviewDish, VisitPlan, VisitPlanStop

# Google Maps directions URLs accept at most 9 waypoints between origin and destination
MAX_DIRECTIONS_STOPS = 11


def _restaurant_payload(restaurant):
    return {
        'id': restaurant.pk,
        'name': restaurant.name,
        'street_address': restaurant.street_address,
        'city': restaurant.city,
        'country': restaurant.country,
        'lat': restaurant.latitude,
        'lng': restaurant.longitude,
        'visited': restaurant.visited,
        'is_pop_up': restaurant.is_pop_up,
        'max_excitement': getattr(restaurant, 'max_excitement', None),
        'avg_excitement': _round_or_none(getattr(restaurant, 'avg_excitement', None), 1),
        'anticipated_count': getattr(restaurant, 'anticipated_count', 0),
        'best_rating': getattr(restaurant, 'best_rating', None),
        'avg_rating': _round_or_none(getattr(restaurant, 'avg_rating', None)),
        'review_count': getattr(restaurant, 'review_count', 0),
        'url': reverse('content:restaurant_detail', args=[restaurant.pk]),
    }


def _round_or_none(value, digits=None):
    return round(value, digits) if value is not None else None


def _visible_reviews(user):
    """Reviews the user may see: never private ones, and drafts only for staff."""
    reviews = Review.objects.filter(is_private=False)
    if not user.is_staff:
        reviews = reviews.exclude(is_draft=True)
    return reviews


def _with_review_ratings(restaurants, user):
    """Annotate best/average review rating and review count from reviews the user may see.

    Subqueries rather than joined aggregates, so other annotations that join
    dishes don't multiply the review rows and skew the average.
    """
    per_restaurant = _visible_reviews(user).filter(restaurant=OuterRef('pk')).order_by().values('restaurant')

    def aggregate(expr):
        return Subquery(per_restaurant.annotate(v=expr).values('v')[:1])

    return restaurants.annotate(
        best_rating=aggregate(Max('rating')),
        avg_rating=aggregate(Avg('rating')),
        review_count=Coalesce(aggregate(Count('pk')), 0, output_field=IntegerField()),
    )


def _stop_payloads(plan):
    return [
        {**_restaurant_payload(stop.restaurant), 'notes': stop.notes}
        for stop in plan.stops.select_related('restaurant')
    ]


def directions_url(stops):
    """Google Maps multi-stop directions link through the located stops, in order."""
    points = [f"{s['lat']},{s['lng']}" for s in stops if s['lat'] is not None and s['lng'] is not None]
    points = points[:MAX_DIRECTIONS_STOPS]
    if len(points) < 2:
        return ''
    params = {'api': '1', 'origin': points[0], 'destination': points[-1], 'travelmode': 'walking'}
    if len(points) > 2:
        params['waypoints'] = '|'.join(points[1:-1])
    return 'https://www.google.com/maps/dir/?' + urlencode(params)


class VisitPlanListView(LoginRequiredMixin, ListView):
    model = VisitPlan
    template_name = 'visit_plan/list.html'
    context_object_name = 'plans'
    paginate_by = 50

    def get_queryset(self):
        qs = VisitPlan.objects.select_related('created_by').annotate(stop_count=Count('stops'))
        query = self.request.GET.get('q', '').strip()
        if query:
            qs = qs.filter(Q(name__unaccent__icontains=query) | Q(notes__unaccent__icontains=query))
        sort = self.request.GET.get('sort')
        if sort == 'name':
            return qs.order_by('name')
        if sort == 'date':
            return qs.order_by('planned_date', '-created_at')
        return qs.order_by('-created_at')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['query'] = self.request.GET.get('q', '').strip()
        context['sort'] = self.request.GET.get('sort', '')
        context['total_count'] = VisitPlan.objects.count()
        plans = list(context['plans'])
        context['plans'] = plans
        stops_by_plan = {}
        stops = VisitPlanStop.objects.filter(plan__in=[p.pk for p in plans]).select_related('restaurant')
        for stop in stops:
            stops_by_plan.setdefault(stop.plan_id, []).append(stop.restaurant)
        for plan in plans:
            plan.stop_restaurants = stops_by_plan.get(plan.pk, [])
        return context


class VisitPlanDetailView(LoginRequiredMixin, DetailView):
    model = VisitPlan
    template_name = 'visit_plan/detail.html'
    context_object_name = 'plan'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        stops = _stop_payloads(self.object)
        context['stops'] = stops
        context['located_count'] = sum(1 for s in stops if s['lat'] is not None)
        context['directions_url'] = directions_url(stops)
        context['directions_truncated'] = context['located_count'] > MAX_DIRECTIONS_STOPS
        context['can_edit'] = self.object.can_edit(self.request.user)
        return context


class VisitPlanPlannerView(LoginRequiredMixin, View):
    """Map-based editor for creating a new plan (no pk) or editing an existing one."""

    template_name = 'visit_plan/planner.html'

    def get(self, request, pk=None):
        plan = None
        if pk is not None:
            plan = get_object_or_404(VisitPlan, pk=pk)
            if not plan.can_edit(request.user):
                return HttpResponseForbidden()

        anticipated = Q(dishes__status=RestaurantDish.STATUS_WISHLIST)
        restaurants = _with_review_ratings(
            Restaurant.objects.annotate(
                max_excitement=Max('dishes__excitement', filter=anticipated),
                avg_excitement=Avg('dishes__excitement', filter=anticipated),
                anticipated_count=Count('dishes', filter=anticipated),
            ),
            request.user,
        ).order_by('name')

        initial = {
            'id': plan.pk if plan else None,
            'name': plan.name if plan else '',
            'planned_date': plan.planned_date.isoformat() if plan and plan.planned_date else '',
            'notes': plan.notes if plan else '',
            'stops': [
                {'restaurant_id': s['id'], 'notes': s['notes']} for s in _stop_payloads(plan)
            ] if plan else [],
        }
        return render(request, self.template_name, {
            'plan': plan,
            'dishes_url_template': reverse('content:api_visit_plan_place_dishes', args=[0]),
            'planner_restaurants': [_restaurant_payload(r) for r in restaurants],
            'planner_initial': initial,
            'save_url': (
                reverse('content:api_visit_plan_update', args=[plan.pk]) if plan
                else reverse('content:api_visit_plan_create')
            ),
        })


class VisitPlanPlaceDishesApiView(LoginRequiredMixin, View):
    """Dishes to want and dishes had at a place, for the planner's map popover."""

    def get(self, request, pk):
        restaurant = get_object_or_404(Restaurant, pk=pk)

        want = [
            {'name': d.dish_name, 'excitement': d.excitement, 'notes': d.notes}
            for d in restaurant.dishes.filter(status=RestaurantDish.STATUS_WISHLIST)
        ]
        want.sort(key=lambda d: (-(d['excitement'] or 0), d['name'].lower()))

        # Had dishes come from reviews (with ratings), plus dishes ticked off without a review
        rated = (
            ReviewDish.objects
            .filter(review__in=_visible_reviews(request.user).filter(restaurant=restaurant))
            .values('menu_item__name', 'menu_item__name_key')
            .annotate(best=Max('dish_rating'), avg=Avg('dish_rating'), times=Count('pk'))
        )
        had = {
            row['menu_item__name_key']: {
                'name': row['menu_item__name'],
                'best_rating': row['best'],
                'avg_rating': _round_or_none(row['avg']),
                'times': row['times'],
            }
            for row in rated
        }
        for dish in restaurant.dishes.filter(status=RestaurantDish.STATUS_HAD):
            had.setdefault(dish.dish_name.strip().lower(), {
                'name': dish.dish_name, 'best_rating': None, 'avg_rating': None, 'times': 0,
            })
        had = sorted(had.values(), key=lambda d: (
            d['best_rating'] is None, -(d['best_rating'] or 0), d['name'].lower(),
        ))

        return JsonResponse({'want': want, 'had': had})


def _parse_plan_payload(body):
    """Validate a save request; returns (cleaned dict, None) or (None, error message)."""
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None, 'Invalid JSON'
    if not isinstance(data, dict):
        return None, 'Invalid JSON'

    name = (data.get('name') or '').strip()
    if not name:
        return None, 'Give the plan a name.'
    if len(name) > 255:
        return None, 'Plan name is too long.'

    planned_date = None
    raw_date = (data.get('planned_date') or '').strip()
    if raw_date:
        try:
            planned_date = date.fromisoformat(raw_date)
        except ValueError:
            return None, 'Planned date must be YYYY-MM-DD.'

    stops = []
    raw_stops = data.get('stops') or []
    if not isinstance(raw_stops, list):
        return None, 'Stops must be a list.'
    for raw in raw_stops:
        if not isinstance(raw, dict):
            return None, 'Each stop must be an object.'
        try:
            restaurant_id = int(raw.get('restaurant_id'))
        except (TypeError, ValueError):
            return None, 'Each stop needs a restaurant.'
        stops.append((restaurant_id, (raw.get('notes') or '').strip()[:500]))

    requested_ids = {rid for rid, _ in stops}
    found_ids = set(Restaurant.objects.filter(pk__in=requested_ids).values_list('pk', flat=True))
    if requested_ids - found_ids:
        return None, 'One or more restaurants no longer exist.'

    return {
        'name': name,
        'planned_date': planned_date,
        'notes': (data.get('notes') or '').strip(),
        'stops': stops,
    }, None


def _save_plan(plan, cleaned):
    with transaction.atomic():
        plan.name = cleaned['name']
        plan.planned_date = cleaned['planned_date']
        plan.notes = cleaned['notes']
        plan.save()
        plan.stops.all().delete()
        VisitPlanStop.objects.bulk_create([
            VisitPlanStop(plan=plan, restaurant_id=rid, position=i, notes=notes)
            for i, (rid, notes) in enumerate(cleaned['stops'])
        ])
    return JsonResponse({
        'id': plan.pk,
        'url': reverse('content:visit_plan_detail', args=[plan.pk]),
    })


class VisitPlanCreateApiView(LoginRequiredMixin, View):
    def post(self, request):
        cleaned, error = _parse_plan_payload(request.body)
        if error:
            return JsonResponse({'error': error}, status=400)
        return _save_plan(VisitPlan(created_by=request.user), cleaned)


class VisitPlanUpdateApiView(LoginRequiredMixin, View):
    def post(self, request, pk):
        plan = get_object_or_404(VisitPlan, pk=pk)
        if not plan.can_edit(request.user):
            return HttpResponseForbidden()
        cleaned, error = _parse_plan_payload(request.body)
        if error:
            return JsonResponse({'error': error}, status=400)
        return _save_plan(plan, cleaned)


class VisitPlanDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk):
        plan = get_object_or_404(VisitPlan, pk=pk)
        if not plan.can_edit(request.user):
            return HttpResponseForbidden()
        plan.delete()
        return redirect('content:visit_plan_list')
