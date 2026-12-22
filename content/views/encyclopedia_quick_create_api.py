from django.http import JsonResponse
from django.views import View
from django.utils.decorators import method_decorator
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import IntegrityError
from content.models import Encyclopedia
from content.utils.encyclopedia_save import (
    EntryInputError, clean_text, duplicate_name_payload, find_entry_by_name, parse_json_object, unique_slug,
    validate_and_save,
)


def is_staff_user(user):
    """Check if user is staff."""
    return user.is_staff


@method_decorator([login_required, user_passes_test(is_staff_user)], name='dispatch')
class EncyclopediaQuickCreateApiView(View):
    """
    API endpoint for quickly creating placeholder Encyclopedia entries.
    Used for inline creation from the similar dishes selection interface.
    Requires authentication and staff permissions.
    """

    def post(self, request, *args, **kwargs):
        """
        Create a new placeholder encyclopedia entry.
        POST body: {
            "name": str (required),
            "source_entry_id": int (optional - if provided, links as similar dish)
        }
        """
        try:
            data = parse_json_object(request)
            name = clean_text(data, 'name')
            region = clean_text(data, 'region')
            source_entry_id = data.get('source_entry_id')

            if not name:
                return JsonResponse({'error': 'Name is required'}, status=400)

            # The existing entry is returned so callers resolving "unlinked" names
            # can link to it instead of failing.
            existing = find_entry_by_name(name)
            if existing:
                return JsonResponse(duplicate_name_payload(name, existing), status=400)

            encyclopedia_entry = Encyclopedia(
                name=name,
                slug=unique_slug(name),
                is_placeholder=True,
                region=region,
                created_by=request.user
            )
            validate_and_save(encyclopedia_entry)

            # Link to source entry as similar dish if provided
            if source_entry_id:
                try:
                    source_entry = Encyclopedia.objects.get(id=source_entry_id)
                    # Add the new placeholder to the source entry's similar dishes
                    # Since similar_dishes is symmetrical, this also adds source to the placeholder's similar dishes
                    source_entry.similar_dishes.add(encyclopedia_entry)
                except Encyclopedia.DoesNotExist:
                    # Source entry not found, but we still created the placeholder successfully
                    pass

            # Return success response with minimal data for widget integration
            return JsonResponse({
                'success': True,
                'entry': {
                    'id': encyclopedia_entry.id,
                    'name': encyclopedia_entry.name,
                    'slug': encyclopedia_entry.slug,
                    'is_placeholder': encyclopedia_entry.is_placeholder,
                }
            })

        except EntryInputError as e:
            return JsonResponse({'error': str(e)}, status=400)
        except IntegrityError as e:
            return JsonResponse({'error': f'Database error: {str(e)}'}, status=500)
        except Exception as e:
            return JsonResponse({'error': str(e)}, status=500)
