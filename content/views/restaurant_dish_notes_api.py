from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from content.models import RestaurantDish
import json
from content.views.staff import StaffView


class RestaurantDishNotesApiView(StaffView):
    """
    API endpoint for editing a RestaurantDish's notes.
    POST body: {"notes": "<text>"}; an empty string clears them.
    """

    def post(self, request, dish_id, *args, **kwargs):
        try:
            data = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({'error': 'Invalid JSON'}, status=400)

        notes = data.get('notes')
        if not isinstance(notes, str):
            return JsonResponse({'error': 'notes must be a string'}, status=400)

        dish = get_object_or_404(RestaurantDish, id=dish_id)
        dish.notes = notes.strip()
        dish.save(update_fields=['notes'])

        return JsonResponse({
            'success': True,
            'dish': {'id': dish.id, 'notes': dish.notes},
        })
