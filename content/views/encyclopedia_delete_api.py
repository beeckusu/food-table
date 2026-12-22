from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse

from content.models import Encyclopedia
from content.utils.encyclopedia_delete import delete_encyclopedia_entry
from content.views.staff import StaffView


class EncyclopediaDeleteApiView(StaffView):
    """
    Permanently delete an encyclopedia entry. Linked dishes and recipes are unlinked;
    child entries move up to the deleted entry's parent.
    """

    def post(self, request, entry_id, *args, **kwargs):
        entry = get_object_or_404(Encyclopedia, id=entry_id)
        parent = delete_encyclopedia_entry(entry)
        if parent:
            redirect_url = reverse('content:encyclopedia_detail', args=[parent.slug])
        else:
            redirect_url = reverse('content:encyclopedia_list')
        return JsonResponse({'success': True, 'redirect_url': redirect_url})
