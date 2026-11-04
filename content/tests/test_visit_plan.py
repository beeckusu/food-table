import json
from datetime import date

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from content.models import Restaurant, VisitPlan, VisitPlanStop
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
