from django.http import JsonResponse
from django.views import View
from django.utils.decorators import method_decorator
from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import get_object_or_404
from content.models import ReviewDish
from content.views.dish_link_api import is_staff_user
import json

RATING_MIN = 0
RATING_MAX = 100


def is_valid_dish_rating(value):
    """A dish rating is an int from 0 to 100, or None to clear it. Bools are rejected."""
    if value is None:
        return True
    return isinstance(value, int) and not isinstance(value, bool) and RATING_MIN <= value <= RATING_MAX


@method_decorator([login_required, user_passes_test(is_staff_user)], name='dispatch')
class ReviewDishRatingApiView(View):
    """
    API endpoint for editing a ReviewDish's rating from the dishes page's edit mode.
    POST body: {"dish_rating": 0-100} to set, or {"dish_rating": null} to clear.
    Saving fires the ReviewDish post_save signal, which recalculates the parent
    review's rating when that rating is auto-calculated.
    """

    def post(self, request, dish_id, *args, **kwargs):
        try:
            data = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({'error': 'Invalid JSON'}, status=400)

        if not isinstance(data, dict) or 'dish_rating' not in data:
            return JsonResponse({'error': 'dish_rating is required'}, status=400)

        dish_rating = data['dish_rating']
        if not is_valid_dish_rating(dish_rating):
            return JsonResponse({
                'error': f'dish_rating must be an integer from {RATING_MIN} to {RATING_MAX}, or null'
            }, status=400)

        dish = get_object_or_404(ReviewDish, id=dish_id, review__is_private=False)
        dish.dish_rating = dish_rating
        dish.save(update_fields=['dish_rating'])
        dish.review.refresh_from_db()

        return JsonResponse({
            'success': True,
            'dish': {'id': dish.id, 'dish_rating': dish.dish_rating},
            'review': {'id': dish.review.id, 'rating': dish.review.rating},
        })
