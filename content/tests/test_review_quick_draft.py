import json
import tempfile
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from content.models import Image, Restaurant, RestaurantDish, Review, ReviewDish

_GIF_BYTES = (
    b'GIF87a\x01\x00\x01\x00\x80\x01\x00\xff\xff\xff\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'
)


def _photo(name='p.gif', content_type='image/gif', data=_GIF_BYTES):
    return SimpleUploadedFile(name, data, content_type=content_type)


class ReviewQuickDraftPageViewTest(TestCase):
    def setUp(self):
        self.url = reverse('content:review_quick_draft')
        User.objects.create_user('staff', password='pw', is_staff=True)
        User.objects.create_user('user', password='pw')

    def test_requires_login(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_non_staff_forbidden(self):
        self.client.login(username='user', password='pw')
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_staff_renders(self):
        self.client.login(username='staff', password='pw')
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'review/quick_draft.html')
        self.assertContains(response, reverse('content:api_review_quick_draft_create'))

    def test_navbar_has_no_quick_draft_link(self):
        self.client.login(username='staff', password='pw')
        self.assertNotContains(self.client.get(reverse('content:restaurant_list')), self.url)

    def test_review_list_links_quick_draft_staff_only(self):
        self.client.login(username='staff', password='pw')
        self.assertContains(self.client.get(reverse('content:review_list')), self.url)
        self.client.login(username='user', password='pw')
        self.assertNotContains(self.client.get(reverse('content:review_list')), self.url)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class ReviewQuickDraftCreateApiTest(TestCase):
    def setUp(self):
        self.url = reverse('content:api_review_quick_draft_create')
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        User.objects.create_user('user', password='pw')
        self.restaurant = Restaurant.objects.create(name='Noodle Bar', visited=False)
        self.client = Client()
        self.client.login(username='staff', password='pw')

    def _payload(self, **overrides):
        payload = {
            'restaurant': {'mode': 'search', 'id': self.restaurant.id},
            'visitDate': '2026-01-10',
            'entryTime': '19:30',
            'partySize': 2,
            'rating': {'overall': 80},
            'review_photo_keys': [],
            'dishes': [],
        }
        payload.update(overrides)
        return payload

    def _post(self, payload, files=None):
        data = {'payload': json.dumps(payload) if not isinstance(payload, str) else payload}
        data.update(files or {})
        return self.client.post(self.url, data)

    # --- permissions ---

    def test_anonymous_redirected(self):
        self.client.logout()
        response = self._post(self._payload())
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Review.objects.count(), 0)

    def test_non_staff_forbidden(self):
        self.client.login(username='user', password='pw')
        self.assertEqual(self._post(self._payload()).status_code, 403)
        self.assertEqual(Review.objects.count(), 0)

    # --- happy paths ---

    def test_creates_draft_review_for_existing_restaurant(self):
        response = self._post(self._payload())
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        review = Review.objects.get(pk=body['review_id'])
        self.assertTrue(review.is_draft)
        self.assertEqual(review.rating, 80)
        self.assertEqual(review.visit_date, date(2026, 1, 10))
        self.assertEqual(review.party_size, 2)
        self.assertEqual(review.restaurant, self.restaurant)
        self.assertEqual(body['review_url'], reverse('content:review_detail', kwargs={'pk': review.id}))
        self.restaurant.refresh_from_db()
        self.assertTrue(self.restaurant.visited)

    def test_defaults_time_and_party_size(self):
        response = self._post(self._payload(entryTime='', partySize=None))
        self.assertEqual(response.status_code, 200, response.content)
        review = Review.objects.get()
        self.assertEqual(review.entry_time.strftime('%H:%M'), '12:00')
        self.assertEqual(review.party_size, 1)

    def test_new_restaurant_by_name(self):
        response = self._post(self._payload(restaurant={'mode': 'new', 'name': 'Taco Spot'}))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(Review.objects.get().restaurant.name, 'Taco Spot')

    def test_new_restaurant_with_address(self):
        response = self._post(self._payload(restaurant={
            'mode': 'new', 'name': 'Taco Spot', 'address': '1 King St', 'city': 'Toronto',
            'province': 'ON', 'country': 'Canada', 'postalCode': 'M5H 1A1', 'googlePlaceId': 'abc',
        }))
        self.assertEqual(response.status_code, 200, response.content)
        r = Review.objects.get().restaurant
        self.assertEqual((r.street_address, r.city, r.province, r.country, r.postal_code, r.google_place_id),
                         ('1 King St', 'Toronto', 'ON', 'Canada', 'M5H 1A1', 'abc'))
        self.assertTrue(r.visited)

    def test_new_pop_up_restaurant(self):
        response = self._post(self._payload(restaurant={
            'mode': 'new', 'name': 'Night Market Bao', 'isPopUp': True, 'website': 'https://bao.example',
        }))
        self.assertEqual(response.status_code, 200, response.content)
        r = Review.objects.get().restaurant
        self.assertTrue(r.is_pop_up)
        self.assertEqual(r.website, 'https://bao.example')

    def test_dishes_and_photos(self):
        payload = self._payload(
            review_photo_keys=['3'],
            dishes=[
                {'name': 'Ramen', 'rating': 90, 'cost': '18.50', 'photo_keys': ['1', '2']},
                {'name': 'Gyoza', 'rating': None, 'cost': None, 'photo_keys': []},
            ],
        )
        files = {'photo_1': _photo('a.gif'), 'photo_2': _photo('b.gif'), 'photo_3': _photo('c.gif')}
        response = self._post(payload, files)
        self.assertEqual(response.status_code, 200, response.content)

        review = Review.objects.get()
        self.assertEqual(review.images.count(), 1)
        ramen = ReviewDish.objects.get(review=review, menu_item__name='Ramen')
        self.assertEqual(ramen.dish_rating, 90)
        self.assertEqual(ramen.cost, Decimal('18.50'))
        self.assertEqual(ramen.images.count(), 2)
        self.assertEqual(list(ramen.images.values_list('order', flat=True)), [0, 1])
        self.assertEqual(ramen.images.first().caption, 'Ramen')
        gyoza = ReviewDish.objects.get(review=review, menu_item__name='Gyoza')
        self.assertIsNone(gyoza.dish_rating)
        self.assertIsNone(gyoza.cost)
        self.assertEqual(Image.objects.count(), 3)

    def test_promotes_wishlist_dish(self):
        wish = RestaurantDish.objects.create(
            dish_name='Ramen', restaurant=self.restaurant, status=RestaurantDish.STATUS_WISHLIST,
        )
        response = self._post(self._payload(dishes=[{'name': 'Ramen', 'photo_keys': []}]))
        self.assertEqual(response.status_code, 200, response.content)
        wish.refresh_from_db()
        self.assertEqual(wish.status, RestaurantDish.STATUS_HAD)
        self.assertEqual(wish.review, Review.objects.get())

    # --- validation (each creates nothing) ---

    def _assert_rejected(self, response):
        self.assertEqual(response.status_code, 400, response.content)
        self.assertFalse(response.json()['success'])
        self.assertEqual(Review.objects.count(), 0)
        self.assertEqual(ReviewDish.objects.count(), 0)
        self.assertEqual(Image.objects.count(), 0)

    def test_malformed_payload(self):
        self._assert_rejected(self._post('{not json'))

    def test_future_date(self):
        future = (date.today() + timedelta(days=5)).isoformat()
        self._assert_rejected(self._post(self._payload(visitDate=future)))

    def test_missing_rating(self):
        self._assert_rejected(self._post(self._payload(rating={})))

    def test_missing_restaurant(self):
        self._assert_rejected(self._post(self._payload(restaurant={})))

    def test_pop_up_without_website(self):
        self._assert_rejected(self._post(self._payload(restaurant={'mode': 'new', 'name': 'Bao', 'isPopUp': True})))
        self.assertFalse(Restaurant.objects.filter(name='Bao').exists())

    def test_new_restaurant_without_name(self):
        self._assert_rejected(self._post(self._payload(restaurant={'mode': 'new', 'name': ''})))

    def test_unknown_restaurant_id_rolls_back(self):
        self._assert_rejected(self._post(self._payload(restaurant={'mode': 'search', 'id': 99999})))

    def test_missing_dish_name(self):
        self._assert_rejected(self._post(self._payload(dishes=[{'name': ' ', 'photo_keys': []}])))

    def test_dish_rating_out_of_range(self):
        self._assert_rejected(self._post(self._payload(dishes=[{'name': 'Ramen', 'rating': 120}])))

    def test_negative_cost(self):
        self._assert_rejected(self._post(self._payload(dishes=[{'name': 'Ramen', 'cost': '-1'}])))

    def test_bad_file_type(self):
        files = {'photo_1': _photo('x.txt', content_type='text/plain', data=b'hello')}
        self._assert_rejected(self._post(self._payload(review_photo_keys=['1']), files))

    def test_oversized_file(self):
        big = _photo('big.gif', data=_GIF_BYTES + b'\x00' * (10 * 1024 * 1024))
        self._assert_rejected(self._post(self._payload(review_photo_keys=['1']), {'photo_1': big}))

    def test_unknown_photo_key(self):
        self._assert_rejected(self._post(self._payload(review_photo_keys=['7'])))

    def test_photo_key_used_twice(self):
        payload = self._payload(review_photo_keys=['1'], dishes=[{'name': 'Ramen', 'photo_keys': ['1']}])
        self._assert_rejected(self._post(payload, {'photo_1': _photo()}))
