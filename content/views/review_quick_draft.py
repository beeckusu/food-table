"""
Quick review draft-builder (FT-202).

Upload a batch of photos, split them into one group per restaurant visit,
quick-rate each group and its dishes, and save each group as a draft Review
that can be finished later in the full review modal.

The page sends one multipart request per group: a `payload` JSON field plus
one `photo_<key>` file per photo. Multipart keeps phone-sized photo batches
out of DATA_UPLOAD_MAX_MEMORY_SIZE, which only counts non-file fields.
"""
import json
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views import View

from content.models import Review, ReviewDish
from content.views.review_shared import (
    link_or_create_wishlist_dish,
    resolve_menu_item,
    resolve_restaurant,
    save_uploaded_image,
    validate_review_data,
)

ALLOWED_PHOTO_TYPES = {'image/jpeg', 'image/png', 'image/webp', 'image/gif'}
MAX_PHOTO_BYTES = 10 * 1024 * 1024


class ReviewQuickDraftPageView(LoginRequiredMixin, View):
    template_name = 'review/quick_draft.html'

    def get(self, request):
        if not request.user.is_staff:
            return HttpResponseForbidden()
        return render(request, self.template_name, {
            'google_maps_api_key': getattr(settings, 'GOOGLE_MAPS_API_KEY', ''),
        })


def _error(errors, status=400):
    if isinstance(errors, str):
        return JsonResponse({'success': False, 'error': errors}, status=status)
    return JsonResponse({'success': False, 'errors': errors}, status=status)


def _parse_optional_rating(value):
    """Returns (rating_or_None, error_or_None)."""
    if value is None or value == '':
        return None, None
    try:
        rating = int(value)
    except (TypeError, ValueError):
        return None, 'Invalid dish rating'
    if rating < 0 or rating > 100:
        return None, 'Dish rating must be between 0 and 100'
    return rating, None


def _parse_optional_cost(value):
    """Returns (Decimal_or_None, error_or_None)."""
    if value is None or value == '':
        return None, None
    try:
        cost = Decimal(str(value))
    except InvalidOperation:
        return None, 'Invalid price'
    if cost < 0 or not cost.is_finite():
        return None, 'Price cannot be negative'
    return cost.quantize(Decimal('0.01')), None


class ReviewQuickDraftCreateApiView(LoginRequiredMixin, View):
    """Create one draft Review (with dishes and photos) from one photo group."""

    def post(self, request):
        if not request.user.is_staff:
            return HttpResponseForbidden()

        try:
            payload = json.loads(request.POST.get('payload') or '')
        except json.JSONDecodeError:
            return _error('Invalid payload JSON')
        if not isinstance(payload, dict):
            return _error('Invalid payload JSON')

        dishes = payload.get('dishes') or []
        if not isinstance(dishes, list) or not all(isinstance(d, dict) for d in dishes):
            return _error('Invalid dishes')

        data = {
            'targetType': 'restaurant',
            'basicInfo': {
                'visitDate': payload.get('visitDate'),
                'entryTime': payload.get('entryTime'),
                'partySize': payload.get('partySize') or 1,
            },
            'restaurant': payload.get('restaurant') or {},
            'rating': {'overall': (payload.get('rating') or {}).get('overall')},
            'dishes': [{'name': (d.get('name') or '').strip()} for d in dishes],
        }
        try:
            errors = validate_review_data(data, dishes_required=False)
        except (TypeError, ValueError):
            return _error({'party_size': 'Invalid party size'})

        parsed_dishes = []
        for i, dish in enumerate(dishes):
            rating, rating_error = _parse_optional_rating(dish.get('rating'))
            if rating_error:
                errors[f'dish_{i}_rating'] = rating_error
            cost, cost_error = _parse_optional_cost(dish.get('cost'))
            if cost_error:
                errors[f'dish_{i}_cost'] = cost_error
            parsed_dishes.append({
                'name': data['dishes'][i]['name'],
                'rating': rating,
                'cost': cost,
                'photo_keys': dish.get('photo_keys') or [],
            })
        if errors:
            return _error(errors)

        photos, photo_error = self._collect_photos(request, payload, parsed_dishes)
        if photo_error:
            return _error({'photos': photo_error})

        with transaction.atomic():
            restaurant, restaurant_error = resolve_restaurant(data['restaurant'], request.user)
            if restaurant_error:
                transaction.set_rollback(True)
                return _error({'restaurant': restaurant_error})

            review = Review.objects.create(
                restaurant=restaurant,
                visit_date=data['basicInfo']['visitDate'],
                entry_time=data['basicInfo']['entryTime'] or '12:00',
                party_size=int(data['basicInfo']['partySize']),
                rating=int(data['rating']['overall']),
                created_by=request.user,
                is_draft=True,
            )

            for order, key in enumerate(payload.get('review_photo_keys') or []):
                save_uploaded_image(review, photos[key], request.user, order=order)

            for dish in parsed_dishes:
                menu_item = resolve_menu_item(restaurant, dish['name'])
                review_dish = ReviewDish.objects.create(
                    review=review,
                    menu_item=menu_item,
                    dish_rating=dish['rating'],
                    cost=dish['cost'],
                )
                link_or_create_wishlist_dish(review, dish['name'], menu_item.encyclopedia_entry, restaurant)
                for order, key in enumerate(dish['photo_keys']):
                    save_uploaded_image(
                        review_dish, photos[key], request.user,
                        caption=dish['name'], alt_text=f"Photo of {dish['name']}", order=order,
                    )

        return JsonResponse({
            'success': True,
            'review_id': review.id,
            'review_url': reverse('content:review_detail', kwargs={'pk': review.id}),
        })

    def _collect_photos(self, request, payload, parsed_dishes):
        """
        Check every referenced photo key has exactly one uploaded file, is used
        only once, and is an allowed image under the size cap.
        Returns ({key: file}, error_or_None).
        """
        review_keys = payload.get('review_photo_keys') or []
        if not isinstance(review_keys, list):
            return None, 'Invalid review photo list'
        all_keys = list(review_keys)
        for dish in parsed_dishes:
            if not isinstance(dish['photo_keys'], list):
                return None, 'Invalid dish photo list'
            all_keys.extend(dish['photo_keys'])

        seen = set()
        photos = {}
        for key in all_keys:
            key = str(key)
            if key in seen:
                return None, f'Photo {key} is used more than once'
            seen.add(key)
            upload = request.FILES.get(f'photo_{key}')
            if upload is None:
                return None, f'Photo {key} was not uploaded'
            if upload.content_type not in ALLOWED_PHOTO_TYPES:
                return None, f'{upload.name}: only JPEG, PNG, WebP and GIF photos are supported'
            if upload.size > MAX_PHOTO_BYTES:
                return None, f'{upload.name}: photo is larger than 10MB'
            photos[key] = upload
        # Normalise keys in the payload to strings so lookups match.
        payload['review_photo_keys'] = [str(k) for k in review_keys]
        for dish in parsed_dishes:
            dish['photo_keys'] = [str(k) for k in dish['photo_keys']]
        return photos, None
