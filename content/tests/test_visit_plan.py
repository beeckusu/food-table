import json
from datetime import date, time

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from content.models import MenuItem, Restaurant, RestaurantDish, Review, ReviewDish, VisitPlan, VisitPlanStop
from content.views.visit_plan import directions_url


def _restaurant(name, lat=None, lng=None, **kwargs):
    # is_pop_up skips geocoding on save; coordinates are then set directly
    r = Restaurant.objects.create(name=name, is_pop_up=True, **kwargs)
    if lat is not None:
        Restaurant.objects.filter(pk=r.pk).update(latitude=lat, longitude=lng, is_pop_up=False)
        r.refresh_from_db()
    return r


class VisitPlanTestBase(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('owner', password='pw')
        self.other = User.objects.create_user('other', password='pw')
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client = Client()
        self.client.login(username='owner', password='pw')
        self.a = _restaurant('Alpha', 43.65, -79.38, city='Toronto')
        self.b = _restaurant('Bravo', 43.66, -79.39, city='Toronto')
        self.c = _restaurant('Charlie Pop-Up')

    def _post_json(self, url, payload, client=None):
        return (client or self.client).post(url, data=json.dumps(payload), content_type='application/json')

    def _review(self, restaurant, rating, **kwargs):
        return Review.objects.create(
            restaurant=restaurant, visit_date=date(2026, 1, 1), entry_time=time(19, 0),
            party_size=2, rating=rating, created_by=self.staff, **kwargs,
        )

    def _plan(self, owner=None, restaurants=()):
        plan = VisitPlan.objects.create(name='Crawl', created_by=owner or self.owner)
        for i, r in enumerate(restaurants):
            VisitPlanStop.objects.create(plan=plan, restaurant=r, position=i)
        return plan


class VisitPlanCreateApiTest(VisitPlanTestBase):
    def test_creates_plan_with_ordered_stops(self):
        resp = self._post_json(reverse('content:api_visit_plan_create'), {
            'name': ' Saturday crawl ',
            'planned_date': '2026-11-07',
            'notes': 'Bring cash',
            'stops': [
                {'restaurant_id': self.b.pk, 'notes': 'Get the dumplings'},
                {'restaurant_id': self.a.pk},
                {'restaurant_id': self.c.pk},
            ],
        })
        self.assertEqual(resp.status_code, 200)
        plan = VisitPlan.objects.get()
        self.assertEqual(resp.json()['url'], reverse('content:visit_plan_detail', args=[plan.pk]))
        self.assertEqual(plan.name, 'Saturday crawl')
        self.assertEqual(plan.planned_date, date(2026, 11, 7))
        self.assertEqual(plan.created_by, self.owner)
        self.assertEqual(
            [(s.restaurant_id, s.position, s.notes) for s in plan.stops.all()],
            [(self.b.pk, 0, 'Get the dumplings'), (self.a.pk, 1, ''), (self.c.pk, 2, '')],
        )

    def test_requires_name(self):
        resp = self._post_json(reverse('content:api_visit_plan_create'), {'name': '  ', 'stops': []})
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(VisitPlan.objects.exists())

    def test_rejects_bad_date(self):
        resp = self._post_json(reverse('content:api_visit_plan_create'), {'name': 'X', 'planned_date': 'soon'})
        self.assertEqual(resp.status_code, 400)

    def test_rejects_unknown_restaurant(self):
        resp = self._post_json(reverse('content:api_visit_plan_create'), {
            'name': 'X', 'stops': [{'restaurant_id': 999999}],
        })
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(VisitPlan.objects.exists())

    def test_rejects_invalid_json(self):
        resp = self.client.post(reverse('content:api_visit_plan_create'), data='nope', content_type='application/json')
        self.assertEqual(resp.status_code, 400)

    def test_requires_login(self):
        resp = self._post_json(reverse('content:api_visit_plan_create'), {'name': 'X'}, client=Client())
        self.assertEqual(resp.status_code, 302)


class VisitPlanUpdateApiTest(VisitPlanTestBase):
    def test_replaces_stops_and_details(self):
        plan = self._plan(restaurants=[self.a, self.b])
        resp = self._post_json(reverse('content:api_visit_plan_update', args=[plan.pk]), {
            'name': 'Renamed', 'planned_date': '', 'notes': '',
            'stops': [{'restaurant_id': self.c.pk}, {'restaurant_id': self.a.pk}],
        })
        self.assertEqual(resp.status_code, 200)
        plan.refresh_from_db()
        self.assertEqual(plan.name, 'Renamed')
        self.assertIsNone(plan.planned_date)
        self.assertEqual(list(plan.stops.values_list('restaurant_id', flat=True)), [self.c.pk, self.a.pk])

    def test_non_owner_forbidden(self):
        plan = self._plan(owner=self.other)
        resp = self._post_json(reverse('content:api_visit_plan_update', args=[plan.pk]), {'name': 'Mine now'})
        self.assertEqual(resp.status_code, 403)
        plan.refresh_from_db()
        self.assertEqual(plan.name, 'Crawl')

    def test_staff_can_edit_any_plan(self):
        plan = self._plan(owner=self.other)
        staff_client = Client()
        staff_client.login(username='staff', password='pw')
        resp = self._post_json(reverse('content:api_visit_plan_update', args=[plan.pk]), {'name': 'Edited'}, client=staff_client)
        self.assertEqual(resp.status_code, 200)


class VisitPlanPagesTest(VisitPlanTestBase):
    def test_list_shows_plans_and_stop_preview(self):
        self._plan(restaurants=[self.a, self.b])
        resp = self.client.get(reverse('content:visit_plan_list'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Crawl')
        self.assertContains(resp, 'Alpha')
        self.assertContains(resp, '2 stops')

    def test_list_search(self):
        self._plan()
        VisitPlan.objects.create(name='Brunch tour', created_by=self.owner)
        resp = self.client.get(reverse('content:visit_plan_list'), {'q': 'brunch'})
        self.assertContains(resp, 'Brunch tour')
        self.assertNotContains(resp, '>Crawl<')

    def test_detail_shows_stops_in_order_with_directions(self):
        plan = self._plan(restaurants=[self.b, self.a, self.c])
        resp = self.client.get(reverse('content:visit_plan_detail', args=[plan.pk]))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode()
        self.assertLess(content.index('Bravo'), content.index('Alpha'))
        self.assertContains(resp, 'No location')
        self.assertContains(resp, 'google.com/maps/dir/')
        self.assertContains(resp, reverse('content:visit_plan_edit', args=[plan.pk]))

    def test_detail_hides_edit_for_non_owner(self):
        plan = self._plan(owner=self.other)
        resp = self.client.get(reverse('content:visit_plan_detail', args=[plan.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, reverse('content:visit_plan_edit', args=[plan.pk]))

    def test_planner_new_renders_all_restaurants(self):
        resp = self.client.get(reverse('content:visit_plan_create'))
        self.assertEqual(resp.status_code, 200)
        ids = {r['id'] for r in resp.context['planner_restaurants']}
        self.assertEqual(ids, {self.a.pk, self.b.pk, self.c.pk})
        self.assertEqual(resp.context['save_url'], reverse('content:api_visit_plan_create'))

    def test_planner_edit_prefills_stops(self):
        plan = self._plan(restaurants=[self.b, self.a])
        resp = self.client.get(reverse('content:visit_plan_edit', args=[plan.pk]))
        self.assertEqual(resp.status_code, 200)
        initial = resp.context['planner_initial']
        self.assertEqual(initial['name'], 'Crawl')
        self.assertEqual([s['restaurant_id'] for s in initial['stops']], [self.b.pk, self.a.pk])
        self.assertEqual(resp.context['save_url'], reverse('content:api_visit_plan_update', args=[plan.pk]))

    def test_planner_edit_forbidden_for_non_owner(self):
        plan = self._plan(owner=self.other)
        resp = self.client.get(reverse('content:visit_plan_edit', args=[plan.pk]))
        self.assertEqual(resp.status_code, 403)

    def test_delete(self):
        plan = self._plan(restaurants=[self.a])
        resp = self.client.post(reverse('content:visit_plan_delete', args=[plan.pk]))
        self.assertRedirects(resp, reverse('content:visit_plan_list'))
        self.assertFalse(VisitPlan.objects.exists())
        self.assertTrue(Restaurant.objects.filter(pk=self.a.pk).exists())

    def test_delete_forbidden_for_non_owner(self):
        plan = self._plan(owner=self.other)
        resp = self.client.post(reverse('content:visit_plan_delete', args=[plan.pk]))
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(VisitPlan.objects.exists())

    def test_navbar_links_to_plans(self):
        resp = self.client.get(reverse('content:visit_plan_list'))
        self.assertContains(resp, f'href="{reverse("content:visit_plan_list")}"')


class PlannerRatingsTest(VisitPlanTestBase):
    def _planner_place(self, restaurant, client=None):
        resp = (client or self.client).get(reverse('content:visit_plan_create'))
        return next(r for r in resp.context['planner_restaurants'] if r['id'] == restaurant.pk)

    def test_best_and_average_rating(self):
        self._review(self.a, 92)
        self._review(self.a, 71)
        self._review(self.a, 80)
        # Several anticipated dishes join extra rows; the average must not be skewed by them
        for name in ('Dumplings', 'Noodles', 'Buns'):
            RestaurantDish.objects.create(restaurant=self.a, dish_name=name, excitement=7)
        place = self._planner_place(self.a)
        self.assertEqual(place['best_rating'], 92)
        self.assertEqual(place['avg_rating'], 81)
        self.assertEqual(place['review_count'], 3)
        self.assertEqual(place['max_excitement'], 7)

    def test_anticipation_counts_only_wishlist_dishes(self):
        RestaurantDish.objects.create(restaurant=self.a, dish_name='Dumplings', excitement=9)
        RestaurantDish.objects.create(restaurant=self.a, dish_name='Noodles', excitement=6)
        RestaurantDish.objects.create(restaurant=self.a, dish_name='Buns')
        RestaurantDish.objects.create(
            restaurant=self.a, dish_name='Soup', excitement=10, status=RestaurantDish.STATUS_HAD,
        )
        self._review(self.a, 85)
        self._review(self.a, 75)
        place = self._planner_place(self.a)
        self.assertEqual(place['max_excitement'], 9)
        self.assertEqual(place['avg_excitement'], 7.5)
        self.assertEqual(place['anticipated_count'], 3)
        self.assertEqual(place['avg_rating'], 80)

    def test_unreviewed_place_has_no_rating(self):
        place = self._planner_place(self.b)
        self.assertIsNone(place['best_rating'])
        self.assertIsNone(place['avg_rating'])
        self.assertEqual(place['review_count'], 0)

    def test_private_reviews_ignored(self):
        self._review(self.a, 95, is_private=True)
        self._review(self.a, 70)
        place = self._planner_place(self.a)
        self.assertEqual((place['best_rating'], place['review_count']), (70, 1))

    def test_drafts_only_count_for_staff(self):
        self._review(self.a, 95, is_draft=True)
        self._review(self.a, 70)
        self.assertEqual(self._planner_place(self.a)['best_rating'], 70)
        staff_client = Client()
        staff_client.login(username='staff', password='pw')
        place = self._planner_place(self.a, client=staff_client)
        self.assertEqual((place['best_rating'], place['review_count']), (95, 2))


class PlannerPlaceDishesApiTest(VisitPlanTestBase):
    def _dishes(self, restaurant, client=None):
        resp = (client or self.client).get(reverse('content:api_visit_plan_place_dishes', args=[restaurant.pk]))
        self.assertEqual(resp.status_code, 200)
        return resp.json()

    def _rate(self, review, dish_name, rating):
        item, _ = MenuItem.objects.get_or_create(
            restaurant=review.restaurant, name_key=dish_name.lower(), defaults={'name': dish_name},
        )
        ReviewDish.objects.create(review=review, menu_item=item, dish_rating=rating)

    def test_want_sorted_by_anticipation(self):
        RestaurantDish.objects.create(restaurant=self.a, dish_name='Buns')
        RestaurantDish.objects.create(restaurant=self.a, dish_name='Dumplings', excitement=9)
        RestaurantDish.objects.create(restaurant=self.a, dish_name='Noodles', excitement=6)
        want = self._dishes(self.a)['want']
        self.assertEqual([(d['name'], d['excitement']) for d in want],
                         [('Dumplings', 9), ('Noodles', 6), ('Buns', None)])

    def test_had_combines_review_ratings_and_unreviewed_dishes(self):
        first = self._review(self.a, 80)
        second = self._review(self.a, 90)
        self._rate(first, 'Soup Dumplings', 84)
        self._rate(second, 'Soup Dumplings', 94)
        self._rate(second, 'Scallion Pancake', 70)
        # Ticked off as had without a review, plus a duplicate of a reviewed dish
        RestaurantDish.objects.create(restaurant=self.a, dish_name='Tea Eggs', status=RestaurantDish.STATUS_HAD)
        RestaurantDish.objects.create(restaurant=self.a, dish_name='soup dumplings', status=RestaurantDish.STATUS_HAD)
        had = self._dishes(self.a)['had']
        self.assertEqual(
            [(d['name'], d['best_rating'], d['avg_rating'], d['times']) for d in had],
            [('Soup Dumplings', 94, 89, 2), ('Scallion Pancake', 70, 70, 1), ('Tea Eggs', None, None, 0)],
        )

    def test_private_review_dish_ratings_hidden(self):
        self._rate(self._review(self.a, 99, is_private=True), 'Secret Dish', 99)
        self.assertEqual(self._dishes(self.a)['had'], [])

    def test_requires_login(self):
        resp = Client().get(reverse('content:api_visit_plan_place_dishes', args=[self.a.pk]))
        self.assertEqual(resp.status_code, 302)


class DirectionsUrlTest(TestCase):
    def test_needs_two_located_stops(self):
        self.assertEqual(directions_url([{'lat': 1, 'lng': 2}, {'lat': None, 'lng': None}]), '')

    def test_origin_waypoints_destination(self):
        url = directions_url([{'lat': 1, 'lng': 2}, {'lat': 3, 'lng': 4}, {'lat': 5, 'lng': 6}])
        self.assertIn('origin=1%2C2', url)
        self.assertIn('waypoints=3%2C4', url)
        self.assertIn('destination=5%2C6', url)


class RestaurantMergeKeepsPlanStopsTest(VisitPlanTestBase):
    def test_merge_repoints_stops_to_surviving_restaurant(self):
        duplicate = _restaurant('Alpha Dup')
        plan = self._plan(restaurants=[duplicate])
        staff_client = Client()
        staff_client.login(username='staff', password='pw')
        # Renaming to an existing name with a blank address merges into the existing row
        target = _restaurant('Target')
        staff_client.post(reverse('content:restaurant_edit', args=[duplicate.pk]), {
            'name': 'Target', 'street_address': '', 'is_pop_up': 'on', 'website': 'https://example.com',
        })
        self.assertFalse(Restaurant.objects.filter(pk=duplicate.pk).exists())
        self.assertEqual(list(plan.stops.values_list('restaurant_id', flat=True)), [target.pk])
