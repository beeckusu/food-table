from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from content.models import FoodFestival, MenuItem, Restaurant, Review, ReviewDish


def make_review(user, name, restaurant=None, **kwargs):
    if restaurant is None and 'food_festival' not in kwargs:
        restaurant = Restaurant.objects.create(name=name)
    defaults = {
        'visit_date': date(2026, 1, 1),
        'entry_time': time(18, 0),
        'party_size': 2,
        'rating': 70,
        'created_by': user,
    }
    defaults.update(kwargs)
    return Review.objects.create(restaurant=restaurant, **defaults)


def rate_dish(review, name, rating, restaurant=None):
    menu_item = MenuItem.objects.create(restaurant=restaurant or review.restaurant, name=name)
    return ReviewDish.objects.create(review=review, menu_item=menu_item, dish_rating=rating)


class ReviewDishRatingSortTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='viewer', password='pw')
        self.client.login(username='viewer', password='pw')
        self.url = reverse('content:review_list')

    def get(self, **params):
        response = self.client.get(self.url, {'sort': 'dish_rating_desc', **params})
        self.assertEqual(response.status_code, 200)
        return response

    def ids(self, **params):
        return [r.pk for r in self.get(**params).context['reviews']]

    def test_orders_by_highest_rated_dish_with_unrated_last(self):
        unrated = make_review(self.user, 'Unrated', rating=99)
        a = make_review(self.user, 'A')
        rate_dish(a, 'Ramen', 95)
        rate_dish(a, 'Gyoza', 40)
        b = make_review(self.user, 'B')
        rate_dish(b, 'Pho', 80)
        c = make_review(self.user, 'C')
        rate_dish(c, 'Taco', 60)
        self.assertEqual(self.ids(), [a.pk, b.pk, c.pk, unrated.pk])

    def test_ties_broken_by_overall_rating(self):
        low = make_review(self.user, 'Low', rating=50)
        rate_dish(low, 'Ramen', 80)
        high = make_review(self.user, 'High', rating=90)
        rate_dish(high, 'Pho', 80)
        self.assertEqual(self.ids(), [high.pk, low.pk])

    def test_zero_rating_ranks_above_unrated(self):
        unrated = make_review(self.user, 'Unrated')
        zero = make_review(self.user, 'Zero')
        rate_dish(zero, 'Burnt Toast', 0)
        self.assertEqual(self.ids(), [zero.pk, unrated.pk])

    def test_festival_review_sorted_by_its_dishes(self):
        other = make_review(self.user, 'Other')
        rate_dish(other, 'Ramen', 60)
        festival = FoodFestival.objects.create(name='Taste of the City')
        vendor = Restaurant.objects.create(name='Vendor')
        fest_review = make_review(self.user, 'Fest', food_festival=festival)
        rate_dish(fest_review, 'Fries', 90, restaurant=vendor)
        self.assertEqual(self.ids(), [fest_review.pk, other.pk])

    def test_combines_with_filters(self):
        a = make_review(self.user, 'A', rating=80)
        rate_dish(a, 'Ramen', 50)
        b = make_review(self.user, 'B', rating=80)
        rate_dish(b, 'Pho', 90)
        c = make_review(self.user, 'C', rating=20)
        rate_dish(c, 'Taco', 99)
        self.assertEqual(self.ids(rating_min=50), [b.pk, a.pk])

    def test_card_shows_top_dish(self):
        review = make_review(self.user, 'A')
        rate_dish(review, 'Ramen', 95)
        rate_dish(review, 'Gyoza', 40)
        response = self.get()
        self.assertContains(response, 'Top dish: Ramen &middot; 95')
        self.assertNotContains(response, 'Top dish: Gyoza')

    def test_sort_option_offered_and_shown_as_active_filter(self):
        response = self.get()
        self.assertContains(response, 'value="dish_rating_desc" selected')
        self.assertIn(
            'Top Dish Rating: High to Low',
            [f['value'] for f in response.context['active_filters']],
        )

    def test_pagination_keeps_sort(self):
        response = self.get()
        self.assertIn('sort=dish_rating_desc', response.context['filter_query_string'])
