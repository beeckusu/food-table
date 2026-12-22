from django.http import JsonResponse
from django.views import View
from django.utils.decorators import method_decorator
from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import get_object_or_404

from content.models import Encyclopedia
from content.utils.encyclopedia_save import EntryInputError, parse_json_object, save_entry


def _is_staff(user):
    return user.is_staff


@method_decorator([login_required, user_passes_test(_is_staff)], name='dispatch')
class EncyclopediaEditApiView(View):

    def get(self, request, entry_id, *args, **kwargs):
        entry = get_object_or_404(Encyclopedia, id=entry_id)

        return JsonResponse({
            'success': True,
            'entry': {
                'id': entry.id,
                'name': entry.name,
                'is_placeholder': entry.is_placeholder,
                'description': entry.description,
                'cuisine_type': entry.cuisine_type or '',
                'dish_category': entry.dish_category or '',
                'region': entry.region or '',
                'cultural_significance': entry.cultural_significance,
                'popular_examples': entry.popular_examples,
                'history': entry.history,
                'parent': {'id': entry.parent.id, 'name': entry.parent.name} if entry.parent else None,
                'similar_dishes': [
                    {'id': d.id, 'name': d.name}
                    for d in entry.similar_dishes.all().order_by('name')
                ],
            }
        })

    def patch(self, request, entry_id, *args, **kwargs):
        entry = get_object_or_404(Encyclopedia, id=entry_id)

        try:
            save_entry(entry, parse_json_object(request))
        except EntryInputError as e:
            return JsonResponse({'error': str(e)}, status=400)

        return JsonResponse({
            'success': True,
            'encyclopedia': {
                'id': entry.id,
                'name': entry.name,
                'slug': entry.slug,
                'description': entry.description,
                'cuisine_type': entry.cuisine_type,
                'dish_category': entry.dish_category,
                'region': entry.region,
            }
        })
