from django.db.models import Q
from django.views.generic import DetailView
from django.views import View
from django.shortcuts import get_object_or_404, redirect
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponseForbidden
from content.models import Restaurant, RestaurantDish, RestaurantDishReference, MenuItem, Review
from content.forms import RestaurantDishForm
from content.utils.opening_hours import weekly_hours


class RestaurantDetailView(LoginRequiredMixin, DetailView):
    model = Restaurant
    template_name = 'restaurant/detail.html'
    context_object_name = 'restaurant'

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        restaurant = self.object
        # A dish had at a review the user can't see stays hidden with it
        context['dishes_had'] = restaurant.dishes.filter(
            Q(review__isnull=True) | Q(review__in=Review.objects.visible_to(self.request.user)),
            status=RestaurantDish.STATUS_HAD,
        ).select_related('review')
        context['dishes_wishlist'] = restaurant.dishes.filter(
            status=RestaurantDish.STATUS_WISHLIST
        ).select_related('encyclopedia_entry').prefetch_related('references')
        context['had_form'] = RestaurantDishForm(initial={'status': RestaurantDish.STATUS_HAD})
        context['wishlist_form'] = RestaurantDishForm(initial={'status': RestaurantDish.STATUS_WISHLIST})
        context['reviews'] = restaurant.reviews.visible_to(self.request.user).prefetch_related(
            'review_dishes'
        ).order_by('-visit_date')
        context['chain_locations'] = restaurant.chain_locations
        periods = list(restaurant.opening_periods.values_list('opens_at', 'closes_at'))
        context['opening_hours'] = weekly_hours(periods) if periods else None
        return context


class RestaurantToggleVisitedView(LoginRequiredMixin, View):
    def post(self, request, pk):
        if not request.user.is_staff:
            return HttpResponseForbidden()
        restaurant = get_object_or_404(Restaurant, pk=pk)
        restaurant.visited = not restaurant.visited
        restaurant.save(update_fields=['visited'])
        return redirect('content:restaurant_detail', pk=pk)


class RestaurantDishCreateView(LoginRequiredMixin, View):
    def post(self, request, pk):
        if not request.user.is_staff:
            return HttpResponseForbidden()
        restaurant = get_object_or_404(Restaurant, pk=pk)
        form = RestaurantDishForm(request.POST)
        if form.is_valid():
            dish = form.save(commit=False)
            dish.restaurant = restaurant
            dish.save()
            _save_references(dish, request.POST)
        return redirect('content:restaurant_detail', pk=pk)


class RestaurantDishUpdateView(LoginRequiredMixin, View):
    def post(self, request, pk, dish_pk):
        if not request.user.is_staff:
            return HttpResponseForbidden()
        restaurant = get_object_or_404(Restaurant, pk=pk)
        dish = get_object_or_404(RestaurantDish, pk=dish_pk, restaurant=restaurant)
        form = RestaurantDishForm(request.POST, instance=dish)
        if form.is_valid():
            form.save()
            dish.references.all().delete()
            _save_references(dish, request.POST)
        return redirect('content:restaurant_detail', pk=pk)


class RestaurantDishDeleteView(LoginRequiredMixin, View):
    def post(self, request, pk, dish_pk):
        if not request.user.is_staff:
            return HttpResponseForbidden()
        restaurant = get_object_or_404(Restaurant, pk=pk)
        dish = get_object_or_404(RestaurantDish, pk=dish_pk, restaurant=restaurant)
        dish.delete()
        return redirect('content:restaurant_detail', pk=pk)


class RestaurantDishMarkTriedView(LoginRequiredMixin, View):
    def post(self, request, pk, dish_pk):
        if not request.user.is_staff:
            return HttpResponseForbidden()
        restaurant = get_object_or_404(Restaurant, pk=pk)
        dish = get_object_or_404(RestaurantDish, pk=dish_pk, restaurant=restaurant)
        dish.status = RestaurantDish.STATUS_HAD
        review_id = request.POST.get('review_id')
        if review_id:
            try:
                dish.review = Review.objects.get(pk=review_id, restaurant=restaurant)
            except Review.DoesNotExist:
                pass
        dish.save()
        carry_classification_to_menu_item(dish)
        return redirect('content:restaurant_detail', pk=pk)


def carry_classification_to_menu_item(dish):
    """
    Once an anticipated dish is tried, hand its encyclopedia classification to
    the matching (same restaurant + name) MenuItem if that has none yet, so
    the classification isn't lost when the dish gets reviewed.
    """
    if not dish.encyclopedia_entry_id:
        return
    MenuItem.objects.filter(
        restaurant=dish.restaurant,
        name_key=dish.dish_name.strip().lower(),
        encyclopedia_entry__isnull=True,
    ).update(encyclopedia_entry=dish.encyclopedia_entry_id)


def _save_references(dish, post_data):
    sources = post_data.getlist('ref_source')
    details = post_data.getlist('ref_source_detail')
    for src, det in zip(sources, details):
        src, det = src.strip()[:255], det.strip()[:255]
        if src or det:
            RestaurantDishReference.objects.create(dish=dish, source=src, source_detail=det)
