from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views import View

from content.models import Encyclopedia, ReviewDish
from content.utils.encyclopedia_save import (
    EntryInputError, clean_text, duplicate_name_payload, find_entry_by_name, parse_json_object, save_entry,
)


def is_staff_user(user):
    """Check if user is staff."""
    return user.is_staff


@method_decorator([login_required, user_passes_test(is_staff_user)], name='dispatch')
class EncyclopediaCreateApiView(View):
    """
    API endpoint for creating a new Encyclopedia entry.
    Optionally links it to a dish if dish_id is provided.
    Requires authentication and staff permissions.
    """

    def post(self, request, *args, **kwargs):
        """
        Create a new encyclopedia entry and optionally link it to a dish.
        Nothing is saved unless the whole request is valid.
        POST body: {
            "name": str (required, must not match an existing entry),
            "description": str (required),
            "cuisine_type": str (optional),
            "dish_category": str (optional),
            "region": str (optional),
            "cultural_significance": str (optional),
            "popular_examples": str (optional),
            "history": str (optional),
            "parent_id": int (optional),
            "similar_dishes_ids": list[int] (optional - IDs of similar dishes to link),
            "dish_id": int (optional - if provided, links the dish to the entry)
        }
        """
        try:
            data = parse_json_object(request)

            name = clean_text(data, 'name')
            existing = find_entry_by_name(name) if name else None
            if existing:
                return JsonResponse(duplicate_name_payload(name, existing), status=400)

            dish = None
            if data.get('dish_id'):
                try:
                    dish = ReviewDish.objects.filter(pk=data['dish_id']).first()
                except (TypeError, ValueError):
                    pass
                if dish is None:
                    return JsonResponse({'error': 'Dish not found'}, status=404)

            with transaction.atomic():
                entry = save_entry(Encyclopedia(created_by=request.user), data)
                if dish:
                    dish.encyclopedia_entry = entry
                    dish.save()
        except EntryInputError as e:
            return JsonResponse({'error': str(e)}, status=400)

        response_data = {
            'success': True,
            'encyclopedia': {
                'id': entry.id,
                'name': entry.name,
                'slug': entry.slug,
                'hierarchy': entry.get_hierarchy_breadcrumb(),
            }
        }
        if dish:
            response_data['dish'] = {'id': dish.id}
        return JsonResponse(response_data)
