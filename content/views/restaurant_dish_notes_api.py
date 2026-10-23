from django.http import JsonResponse
from django.views import View
from django.utils.decorators import method_decorator
from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import get_object_or_404
from content.models import RestaurantDish
from content.views.dish_link_api import is_staff_user
import json


@method_decorator([login_required, user_passes_test(is_staff_user)], name='dispatch')
class RestaurantDishNotesApiView(View):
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
