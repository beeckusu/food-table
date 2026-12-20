from datetime import date, time

from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse

from content.models import Encyclopedia, FoodFestival, MenuItem, Restaurant, RestaurantDish, Review, ReviewDish


class ReviewDraftVisibilityTest(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.regular = User.objects.create_user('regular', password='pw')
        self.restaurant = Restaurant.objects.create(name='Noodle House', visited=True)

        self.final_review = Review.objects.create(
            restaurant=self.restaurant,
            visit_date=date(2025, 1, 15),
            entry_time=time(18, 30),
            party_size=2,
            rating=80,
            created_by=self.staff,
        )
        self.draft_review = Review.objects.create(
            restaurant=self.restaurant,
            visit_date=date(2025, 2, 1),
            entry_time=time(19, 0),
            party_size=2,
            rating=70,
            created_by=self.staff,
            is_draft=True,
        )

    def test_list_excludes_drafts_for_non_staff(self):
        client = Client()
        client.login(username='regular', password='pw')
        response = client.get(reverse('content:review_list'))

        reviews = list(response.context['reviews'])
        self.assertIn(self.final_review, reviews)
        self.assertNotIn(self.draft_review, reviews)

    def test_list_includes_drafts_for_staff(self):
        client = Client()
        client.login(username='staff', password='pw')
        response = client.get(reverse('content:review_list'))

        reviews = list(response.context['reviews'])
        self.assertIn(self.final_review, reviews)
        self.assertIn(self.draft_review, reviews)

    def test_total_reviews_count_excludes_drafts_for_non_staff(self):
        client = Client()
        client.login(username='regular', password='pw')
        response = client.get(reverse('content:review_list'))
        self.assertEqual(response.context['total_reviews'], 1)

    def test_total_reviews_count_includes_drafts_for_staff(self):
        client = Client()
        client.login(username='staff', password='pw')
        response = client.get(reverse('content:review_list'))
        self.assertEqual(response.context['total_reviews'], 2)

    def test_detail_404s_for_non_staff_on_draft(self):
        client = Client()
        client.login(username='regular', password='pw')
        response = client.get(reverse('content:review_detail', kwargs={'pk': self.draft_review.pk}))
        self.assertEqual(response.status_code, 404)

    def test_detail_visible_to_staff_on_draft(self):
        client = Client()
        client.login(username='staff', password='pw')
        response = client.get(reverse('content:review_detail', kwargs={'pk': self.draft_review.pk}))
        self.assertEqual(response.status_code, 200)

    def test_related_reviews_excludes_drafts_for_non_staff(self):
        client = Client()
        client.login(username='regular', password='pw')
        response = client.get(reverse('content:review_detail', kwargs={'pk': self.final_review.pk}))
        self.assertEqual(response.status_code, 200)
        related = list(response.context['related_reviews'])
        self.assertNotIn(self.draft_review, related)


class DraftVisibilityOutsideReviewPagesTest(TestCase):
    """Drafts must not leak through pages that list reviews or their dishes."""

    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.regular = User.objects.create_user('regular', password='pw')
        self.restaurant = Restaurant.objects.create(name='Noodle House', visited=True)
        self.festival = FoodFestival.objects.create(name='Night Market')
        self.festival.restaurants.add(self.restaurant)
        self.entry = Encyclopedia.objects.create(name='Ramen', slug='ramen', description='Noodle soup', created_by=self.staff)
        menu_item = MenuItem.objects.create(
            restaurant=self.restaurant, name='Secret ramen', encyclopedia_entry=self.entry)

        details = {'visit_date': date(2025, 2, 1), 'entry_time': time(19, 0), 'party_size': 2, 'rating': 70,
                   'created_by': self.staff, 'is_draft': True}
        self.draft = Review.objects.create(restaurant=self.restaurant, title='Unfinished thoughts', **details)
        self.draft_dish = ReviewDish.objects.create(review=self.draft, menu_item=menu_item, dish_rating=90)
        self.festival_draft = Review.objects.create(food_festival=self.festival, **details)
        self.had_dish = RestaurantDish.objects.create(
            restaurant=self.restaurant, food_festival=self.festival, dish_name='Secret ramen',
            status=RestaurantDish.STATUS_HAD, review=self.draft)

    def get(self, user, name, query='', **kwargs):
        self.client.force_login(user)
        response = self.client.get(reverse(f'content:{name}', kwargs=kwargs) + query)
        self.assertEqual(response.status_code, 200)
        return response

    def assert_staff_only(self, item, items_for):
        self.assertIn(item, items_for(self.staff))
        self.assertNotIn(item, items_for(self.regular))

    def test_home(self):
        self.assert_staff_only(self.draft, lambda u: self.get(u, 'home').context['recent_reviews'])
        self.assertEqual(self.get(self.regular, 'home').context['stats']['review_count'], 0)

    def test_global_search(self):
        self.assert_staff_only(
            self.draft, lambda u: self.get(u, 'global_search', '?q=unfinished&type=review').context['results'])

    def test_dish_list(self):
        self.assert_staff_only(self.draft_dish, lambda u: self.get(u, 'review_dish_list').context['review_dishes'])
        self.assertEqual(self.get(self.regular, 'review_dish_list').context['tried_total'], 0)

    def test_restaurant(self):
        def page(user):
            return self.get(user, 'restaurant_detail', pk=self.restaurant.pk).context
        self.assert_staff_only(self.draft, lambda u: page(u)['reviews'])
        self.assert_staff_only(self.had_dish, lambda u: page(u)['dishes_had'])

    def test_food_festival(self):
        def page(user):
            return self.get(user, 'food_festival_detail', pk=self.festival.pk).context
        self.assert_staff_only(self.festival_draft, lambda u: page(u)['reviews'])
        self.assert_staff_only(self.had_dish, lambda u: page(u)['restaurant_groups'][0]['dishes_had'])

    def test_encyclopedia(self):
        self.assert_staff_only(
            self.draft_dish,
            lambda u: self.get(u, 'encyclopedia_detail', slug=self.entry.slug).context['related_review_dishes'])

    def test_planner_dishes(self):
        self.assert_staff_only(
            'Secret ramen',
            lambda u: [d['name'] for d in
                       self.get(u, 'api_visit_plan_place_dishes', pk=self.restaurant.pk).json()['had']])

    def test_dish_had_without_a_review_is_still_shown(self):
        self.had_dish.review = None
        self.had_dish.save()
        page = self.get(self.regular, 'restaurant_detail', pk=self.restaurant.pk)
        self.assertIn(self.had_dish, page.context['dishes_had'])
