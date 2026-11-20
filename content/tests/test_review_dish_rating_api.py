import json
from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase, Client
from django.urls import reverse

from content.models import Restaurant, Review
from content.tests.test_review_rating_calculation import make_review_dish


class ReviewDishRatingApiViewTest(TestCase):
    """FT-207: staff edit a dish's rating from the dishes page's edit mode."""

    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.restaurant = Restaurant.objects.create(name='Noodle House')
        self.review = Review.objects.create(
            restaurant=self.restaurant, visit_date=date(2026, 1, 1), entry_time=time(18, 0),
            party_size=2, rating=70, created_by=self.staff,
        )
        self.dish = make_review_dish(self.review, 'Ramen', dish_rating=60)
        self.client = Client()
        self.client.login(username='staff', password='pw')
        self.url = reverse('content:api_dish_rating', args=[self.dish.pk])

    def post(self, body, url=None):
        return self.client.post(url or self.url, data=json.dumps(body), content_type='application/json')

    def test_requires_login(self):
        response = Client().post(self.url, data=json.dumps({'dish_rating': 50}), content_type='application/json')
        self.assertNotEqual(response.status_code, 200)

    def test_non_staff_blocked(self):
        # user_passes_test redirects to login, matching the other staff-only dish APIs
        User.objects.create_user('user', password='pw')
        client = Client()
        client.login(username='user', password='pw')
        response = client.post(self.url, data=json.dumps({'dish_rating': 50}), content_type='application/json')
        self.assertNotEqual(response.status_code, 200)
        self.dish.refresh_from_db()
        self.assertEqual(self.dish.dish_rating, 60)

    def test_sets_rating(self):
        response = self.post({'dish_rating': 85})
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.content)
        self.assertTrue(data['success'])
        self.assertEqual(data['dish'], {'id': self.dish.pk, 'dish_rating': 85})
        self.dish.refresh_from_db()
        self.assertEqual(self.dish.dish_rating, 85)

    def test_boundaries_accepted(self):
        for value in (0, 100):
            self.assertEqual(self.post({'dish_rating': value}).status_code, 200)
            self.dish.refresh_from_db()
            self.assertEqual(self.dish.dish_rating, value)

    def test_null_clears_rating(self):
        response = self.post({'dish_rating': None})
        self.assertEqual(response.status_code, 200)
        self.dish.refresh_from_db()
        self.assertIsNone(self.dish.dish_rating)

    def test_invalid_values_rejected(self):
        for value in (-1, 101, 'abc', '50', True, 50.5):
            with self.subTest(value=value):
                self.assertEqual(self.post({'dish_rating': value}).status_code, 400)
        self.dish.refresh_from_db()
        self.assertEqual(self.dish.dish_rating, 60)

    def test_missing_key_rejected(self):
        self.assertEqual(self.post({}).status_code, 400)

    def test_non_object_body_rejected(self):
        self.assertEqual(self.post([1, 2]).status_code, 400)

    def test_invalid_json_rejected(self):
        response = self.client.post(self.url, data='not json', content_type='application/json')
        self.assertEqual(response.status_code, 400)

    def test_unknown_dish_404(self):
        response = self.post({'dish_rating': 50}, url=reverse('content:api_dish_rating', args=[999999]))
        self.assertEqual(response.status_code, 404)

    def test_private_review_dish_404(self):
        self.review.is_private = True
        self.review.save()
        self.assertEqual(self.post({'dish_rating': 50}).status_code, 404)

    def test_auto_calculated_review_rating_is_recalculated(self):
        other = make_review_dish(self.review, 'Gyoza', dish_rating=80)
        self.review.metadata['rating_auto_calculated'] = True
        self.review.save()
        response = self.post({'dish_rating': 100})
        self.assertEqual(response.status_code, 200)
        self.review.refresh_from_db()
        expected = self.review._calculate_rating_from_dishes()
        self.assertEqual(self.review.rating, expected)
        self.assertEqual(json.loads(response.content)['review'], {'id': self.review.pk, 'rating': expected})
        self.assertEqual(expected, 90)  # average of 100 and 80
        self.assertEqual(other.dish_rating, 80)

    def test_manual_review_rating_is_kept(self):
        self.post({'dish_rating': 10})
        self.review.refresh_from_db()
        self.assertEqual(self.review.rating, 70)


class ReviewDishListEditModeTest(TestCase):
    """FT-207: the edit-mode toggle and rating inputs on the dishes page."""

    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.user = User.objects.create_user('user', password='pw')
        restaurant = Restaurant.objects.create(name='Noodle House')
        review = Review.objects.create(
            restaurant=restaurant, visit_date=date(2026, 1, 1), entry_time=time(18, 0),
            party_size=2, rating=70, created_by=self.staff,
        )
        self.dish = make_review_dish(review, 'Ramen', dish_rating=60)
        self.url = reverse('content:review_dish_list')
        self.rating_url = reverse('content:api_dish_rating', args=[self.dish.pk])

    def get(self, username, query=''):
        client = Client()
        client.login(username=username, password='pw')
        return client.get(self.url + query)

    def test_staff_see_toggle_and_inputs(self):
        response = self.get('staff')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="editModeToggle"')
        self.assertContains(response, 'rating-input')
        self.assertContains(response, f'data-url="{self.rating_url}"')

    def test_non_staff_see_neither(self):
        response = self.get('user')
        self.assertNotContains(response, 'id="editModeToggle"')
        self.assertNotContains(response, 'rating-input')

    def test_toggle_hidden_on_anticipated_tab(self):
        response = self.get('staff', '?dish_kind=anticipated')
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="editModeToggle"')
