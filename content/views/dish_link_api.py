from django.http import JsonResponse
from django.shortcuts import get_object_or_404

from content.models import Encyclopedia, RestaurantDish, ReviewDish
from content.utils.encyclopedia_save import EntryInputError, parse_json_object
from content.views.staff import StaffView


class BaseDishLinkApiView(StaffView):
    """
    Links a dish to an encyclopedia entry (POST {"encyclopedia_id": <id>}) or
    unlinks it (DELETE). Subclasses say which kind of dish.
    """
    model = None

    def post(self, request, dish_id, *args, **kwargs):
        try:
            encyclopedia_id = parse_json_object(request).get('encyclopedia_id')
        except EntryInputError as e:
            return JsonResponse({'error': str(e)}, status=400)
        if not encyclopedia_id:
            return JsonResponse({'error': 'encyclopedia_id is required'}, status=400)

        return self.set_entry(dish_id, get_object_or_404(Encyclopedia, id=encyclopedia_id))

    def delete(self, request, dish_id, *args, **kwargs):
        return self.set_entry(dish_id, None)

    def set_entry(self, dish_id, entry):
        dish = get_object_or_404(self.model, id=dish_id)
        dish.encyclopedia_entry = entry
        dish.save()
        return JsonResponse({
            'success': True,
            'dish': {
                'id': dish.id,
                'encyclopedia_entry': entry and {
                    'id': entry.id,
                    'name': entry.name,
                    'slug': entry.slug,
                    'hierarchy': entry.get_hierarchy_breadcrumb(),
                },
            },
        })


class DishLinkApiView(BaseDishLinkApiView):
    """Dishes on a review."""
    model = ReviewDish


class RestaurantDishLinkApiView(BaseDishLinkApiView):
    """Dishes at a restaurant, e.g. anticipated/wishlist ones."""
    model = RestaurantDish
