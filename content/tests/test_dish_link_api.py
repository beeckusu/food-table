import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from content.models import Encyclopedia, MenuItem, Restaurant, RestaurantDish, Review, ReviewDish


class DishLinkApiTest(TestCase):
    """Both kinds of dish are linked and unlinked through the same request/response shape."""

    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client.force_login(self.staff)
        self.entry = Encyclopedia.objects.create(name='Pad Thai', slug='pad-thai', description='Noodles')
        restaurant = Restaurant.objects.create(name='R')
        review = Review.objects.create(restaurant=restaurant, visit_date='2026-01-01', entry_time='12:00',
                                       party_size=1, rating=80, created_by=self.staff)
        menu_item = MenuItem.objects.create(restaurant=restaurant, name='Pad Thai')
        self.cases = [
            ('content:api_dish_link', ReviewDish.objects.create(review=review, menu_item=menu_item)),
            ('content:api_restaurant_dish_link', RestaurantDish.objects.create(restaurant=restaurant, dish_name='Wish')),
        ]

    def post(self, url, body):
        return self.client.post(url, body, content_type='application/json')

    def each(self):
        for name, dish in self.cases:
            with self.subTest(name=name):
                yield reverse(name, args=[dish.pk]), dish

    def test_link_and_unlink(self):
        for url, dish in self.each():
            response = self.post(url, json.dumps({'encyclopedia_id': self.entry.pk}))
            self.assertEqual(response.json(), {'success': True, 'dish': {'id': dish.pk, 'encyclopedia_entry': {
                'id': self.entry.pk, 'name': 'Pad Thai', 'slug': 'pad-thai', 'hierarchy': ''}}})
            self.assertEqual(type(dish).objects.get(pk=dish.pk).encyclopedia_entry, self.entry)

            response = self.client.delete(url)
            self.assertEqual(response.json(), {'success': True, 'dish': {'id': dish.pk, 'encyclopedia_entry': None}})
            self.assertIsNone(type(dish).objects.get(pk=dish.pk).encyclopedia_entry)

    def test_bad_requests(self):
        for url, _ in self.each():
            self.assertEqual(self.post(url, '{').status_code, 400)
            self.assertEqual(self.post(url, '{}').status_code, 400)
            self.assertEqual(self.post(url, '{"encyclopedia_id": 999999}').status_code, 404)

    def test_requires_staff(self):
        self.client.force_login(User.objects.create_user('visitor', password='pw'))
        for url, dish in self.each():
            self.assertEqual(self.post(url, json.dumps({'encyclopedia_id': self.entry.pk})).status_code, 302)
            self.assertIsNone(type(dish).objects.get(pk=dish.pk).encyclopedia_entry)
