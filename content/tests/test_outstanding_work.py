from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase, Client
from django.urls import reverse

from content.models import (
    Encyclopedia, MenuItem, Restaurant, RestaurantDish, Review, ReviewDish,
)
from content.views.outstanding import OutstandingWorkView


def make_entry(name):
    return Encyclopedia.objects.create(
        name=name, slug=name.lower(), description=f'{name} description', is_placeholder=False,
    )


def make_review(restaurant, user, **kwargs):
    defaults = dict(
        visit_date=date(2025, 1, 15), entry_time=time(18, 30), party_size=2, rating=80,
    )
    defaults.update(kwargs)
    return Review.objects.create(restaurant=restaurant, created_by=user, **defaults)


class OutstandingWorkAccessTest(TestCase):
    def setUp(self):
        User.objects.create_user('staff', password='pw', is_staff=True)
        User.objects.create_user('regular', password='pw')
        self.url = reverse('content:outstanding')

    def test_anonymous_redirected_to_login(self):
        response = Client().get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn('login', response.url)

    def test_non_staff_forbidden(self):
        client = Client()
        client.login(username='regular', password='pw')
        self.assertEqual(client.get(self.url).status_code, 403)

    def test_staff_sees_empty_states(self):
        client = Client()
        client.login(username='staff', password='pw')
        response = client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_count'], 0)
        self.assertContains(response, 'Nothing outstanding', count=4)

    def test_nav_link_only_for_staff(self):
        client = Client()
        client.login(username='staff', password='pw')
        self.assertContains(client.get(reverse('content:review_list')), self.url)

        client = Client()
        client.login(username='regular', password='pw')
        self.assertNotContains(client.get(reverse('content:review_list')), self.url)


class OutstandingWorkContentTest(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.restaurant = Restaurant.objects.create(name='Noodle House', visited=True)
        self.entry = make_entry('Ramen')
        self.client = Client()
        self.client.login(username='staff', password='pw')

    def get_context(self):
        response = self.client.get(reverse('content:outstanding'))
        self.assertEqual(response.status_code, 200)
        return response.context

    def test_lists_only_draft_reviews(self):
        draft = make_review(self.restaurant, self.staff, is_draft=True)
        make_review(self.restaurant, self.staff)

        context = self.get_context()
        self.assertEqual(list(context['draft_reviews']), [draft])
        self.assertEqual(context['draft_count'], 1)

    def test_lists_only_unrated_wishlist_dishes(self):
        unrated = RestaurantDish.objects.create(restaurant=self.restaurant, dish_name='Gyoza')
        RestaurantDish.objects.create(restaurant=self.restaurant, dish_name='Ramen', excitement=7)
        RestaurantDish.objects.create(
            restaurant=self.restaurant, dish_name='Bao', status=RestaurantDish.STATUS_HAD,
        )

        context = self.get_context()
        self.assertEqual(list(context['unrated_dishes']), [unrated])
        self.assertEqual(context['unrated_count'], 1)
        self.assertEqual(
            context['unrated_url'],
            reverse('content:review_dish_list') + '?dish_kind=anticipated&excitement_status=unrated',
        )

    def test_lists_unlinked_anticipated_dishes(self):
        unlinked = RestaurantDish.objects.create(restaurant=self.restaurant, dish_name='Gyoza')
        RestaurantDish.objects.create(
            restaurant=self.restaurant, dish_name='Tonkotsu', encyclopedia_entry=self.entry,
        )
        RestaurantDish.objects.create(
            restaurant=self.restaurant, dish_name='Bao', status=RestaurantDish.STATUS_HAD,
        )

        context = self.get_context()
        self.assertEqual(list(context['unlinked_anticipated']), [unlinked])
        self.assertEqual(context['unlinked_anticipated_count'], 1)

    def test_unlinked_tried_lists_each_menu_item_once(self):
        unlinked = MenuItem.objects.create(restaurant=self.restaurant, name='Shoyu Ramen')
        linked = MenuItem.objects.create(
            restaurant=self.restaurant, name='Tonkotsu', encyclopedia_entry=self.entry,
        )
        MenuItem.objects.create(restaurant=self.restaurant, name='Never Reviewed')

        first = make_review(self.restaurant, self.staff)
        second = make_review(self.restaurant, self.staff, visit_date=date(2025, 3, 1))
        first_dish = ReviewDish.objects.create(review=first, menu_item=unlinked)
        ReviewDish.objects.create(review=second, menu_item=unlinked)
        ReviewDish.objects.create(review=first, menu_item=linked)

        context = self.get_context()
        rows = context['unlinked_tried']
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row['dish_name'], 'Shoyu Ramen')
        self.assertEqual(row['id'], first_dish.id)
        self.assertEqual(row['review_count'], 2)
        self.assertEqual(row['latest_review_id'], second.id)
        self.assertEqual(context['unlinked_tried_count'], 1)
        self.assertEqual(context['unlinked_count'], 1)

    def test_unlinked_tried_badge_targets_review_dish_link_api(self):
        item = MenuItem.objects.create(restaurant=self.restaurant, name='Shoyu Ramen')
        review_dish = ReviewDish.objects.create(
            review=make_review(self.restaurant, self.staff), menu_item=item,
        )
        response = self.client.get(reverse('content:outstanding'))
        self.assertContains(response, f'data-dish-id="{review_dish.id}"')
        self.assertContains(response, 'encyclopedia-badge-unlinked')

    def test_sections_are_capped_but_counts_are_full(self):
        limit = OutstandingWorkView.SECTION_LIMIT
        RestaurantDish.objects.bulk_create([
            RestaurantDish(restaurant=self.restaurant, dish_name=f'Dish {i}')
            for i in range(limit + 3)
        ])

        context = self.get_context()
        self.assertEqual(len(context['unrated_dishes']), limit)
        self.assertEqual(context['unrated_count'], limit + 3)
        response = self.client.get(reverse('content:outstanding'))
        self.assertContains(response, f'View all {limit + 3}')

    def test_draft_row_opens_review_modal_in_place(self):
        draft = make_review(self.restaurant, self.staff, is_draft=True)
        response = self.client.get(reverse('content:outstanding'))
        self.assertContains(response, 'id="reviewModal"')
        self.assertContains(response, 'review-edit-trigger')
        self.assertContains(response, f'data-review-id="{draft.pk}"')
        self.assertContains(response, 'data-stay-on-page="true"')
