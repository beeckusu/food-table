import json

from django.contrib.auth.decorators import login_required, user_passes_test
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views import View

from content.models import Encyclopedia
from content.utils.encyclopedia_merge import merge_encyclopedia_entries


def _is_staff(user):
    return user.is_staff


@method_decorator([login_required, user_passes_test(_is_staff)], name='dispatch')
class EncyclopediaMergeApiView(View):
    """
    Merge a duplicate encyclopedia entry into another one.
    POST body: {"target_id": <id>}. The entry in the URL is deleted; target survives.
    """

    def post(self, request, entry_id, *args, **kwargs):
        try:
            data = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({'error': 'Invalid JSON'}, status=400)

        target_id = data.get('target_id')
        if not target_id:
            return JsonResponse({'error': 'target_id is required'}, status=400)

        source = get_object_or_404(Encyclopedia, id=entry_id)
        target = get_object_or_404(Encyclopedia, id=target_id)

        try:
            target = merge_encyclopedia_entries(source, target)
        except ValidationError as e:
            return JsonResponse({'error': ' '.join(e.messages)}, status=400)

        return JsonResponse({
            'success': True,
            'target': {
                'id': target.id,
                'name': target.name,
                'slug': target.slug,
                'url': reverse('content:encyclopedia_detail', args=[target.slug]),
            },
        })
