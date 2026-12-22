import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from content.models import Encyclopedia, MenuItem, Restaurant, Review, ReviewDish


def make_entry(name, slug, **kwargs):
    kwargs.setdefault('description', f'About {name}')
    return Encyclopedia.objects.create(name=name, slug=slug, **kwargs)


class StaffApiTestCase(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client.force_login(self.staff)

    def send(self, method, url, body):
        return getattr(self.client, method)(url, json.dumps(body), content_type='application/json')


class EncyclopediaCreateApiViewTest(StaffApiTestCase):
    def setUp(self):
        super().setUp()
        self.url = reverse('content:api_encyclopedia_create')

    def create(self, **body):
        return self.send('post', self.url, {'name': 'Pad Thai', 'description': 'Noodles', **body})

    def test_creates_entry_with_all_fields(self):
        parent = make_entry('Thai', 'thai')
        similar = make_entry('Pad See Ew', 'pad-see-ew')

        response = self.create(
            cuisine_type=' Thai ', dish_category='Noodles', region='',
            cultural_significance='c', popular_examples='p', history='h',
            parent_id=str(parent.id), similar_dishes_ids=[str(similar.id)],
        )

        self.assertEqual(response.status_code, 200)
        entry = Encyclopedia.objects.get(slug='pad-thai')
        self.assertEqual(response.json()['encyclopedia'], {
            'id': entry.id, 'name': 'Pad Thai', 'slug': 'pad-thai', 'hierarchy': 'Thai',
        })
        self.assertEqual(entry.cuisine_type, 'Thai')
        self.assertIsNone(entry.region)
        self.assertEqual(entry.history, 'h')
        self.assertEqual(entry.parent, parent)
        self.assertEqual(entry.created_by, self.staff)
        self.assertFalse(entry.is_placeholder)
        self.assertEqual(list(entry.similar_dishes.all()), [similar])

    def test_links_dish(self):
        restaurant = Restaurant.objects.create(name='R')
        review = Review.objects.create(
            restaurant=restaurant, visit_date='2026-01-01', entry_time='12:00',
            party_size=1, rating=80, created_by=self.staff)
        dish = ReviewDish.objects.create(review=review, menu_item=MenuItem.objects.create(restaurant=restaurant, name='Pad Thai'))

        response = self.create(dish_id=dish.id)

        self.assertEqual(response.status_code, 200)
        dish.refresh_from_db()
        self.assertEqual(dish.encyclopedia_entry.slug, 'pad-thai')
        self.assertEqual(response.json()['dish'], {'id': dish.id})

    def test_missing_dish_creates_nothing(self):
        self.assertEqual(self.create(dish_id=999999).status_code, 404)
        self.assertFalse(Encyclopedia.objects.exists())

    def test_name_and_description_required(self):
        self.assertEqual(self.create(name=' ').status_code, 400)
        self.assertEqual(self.create(description='').status_code, 400)
        self.assertFalse(Encyclopedia.objects.exists())

    def test_duplicate_name_returns_existing_entry(self):
        existing = make_entry('Pad Thai', 'pad-thai', description='', is_placeholder=True)

        response = self.create(name='pad thai')

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()['existing_entry']['id'], existing.id)
        self.assertEqual(Encyclopedia.objects.count(), 1)

    def test_slug_collision_gets_suffix(self):
        make_entry('Pad-Thai', 'pad-thai')
        self.assertEqual(self.create().json()['encyclopedia']['slug'], 'pad-thai-1')

    def test_invalid_similar_dish_creates_nothing(self):
        for ids in ([999999], ['nope'], 'nope'):
            with self.subTest(ids=ids):
                self.assertEqual(self.create(similar_dishes_ids=ids).status_code, 400)
                self.assertFalse(Encyclopedia.objects.exists())

    def test_invalid_parent_creates_nothing(self):
        self.assertEqual(self.create(parent_id=999999).status_code, 400)
        self.assertFalse(Encyclopedia.objects.exists())

    def test_malformed_body(self):
        self.assertEqual(self.client.post(self.url, '{', content_type='application/json').status_code, 400)
        self.assertEqual(self.send('post', self.url, []).status_code, 400)

    def test_requires_staff(self):
        self.client.force_login(User.objects.create_user('visitor', password='pw'))
        self.assertEqual(self.create().status_code, 302)
        self.assertFalse(Encyclopedia.objects.exists())


class EncyclopediaEditApiViewTest(StaffApiTestCase):
    def setUp(self):
        super().setUp()
        self.thai = make_entry('Thai', 'thai')
        self.entry = make_entry('Pad Thai', 'pad-thai', parent=self.thai, region='Bangkok')
        self.url = reverse('content:api_encyclopedia_edit', args=[self.entry.id])

    def patch(self, **body):
        response = self.send('patch', self.url, body)
        self.entry.refresh_from_db()
        return response

    def test_get_returns_parent(self):
        data = self.client.get(self.url).json()['entry']
        self.assertEqual(data['parent'], {'id': self.thai.id, 'name': 'Thai'})
        self.assertEqual(data['region'], 'Bangkok')

    def test_get_without_parent(self):
        url = reverse('content:api_encyclopedia_edit', args=[self.thai.id])
        self.assertIsNone(self.client.get(url).json()['entry']['parent'])

    def test_partial_update_leaves_other_fields_alone(self):
        self.assertEqual(self.patch(history='Old').status_code, 200)
        self.assertEqual(self.entry.history, 'Old')
        self.assertEqual(self.entry.region, 'Bangkok')
        self.assertEqual(self.entry.parent, self.thai)

    def test_changes_and_clears_parent(self):
        noodles = make_entry('Noodles', 'noodles')
        self.assertEqual(self.patch(parent_id=noodles.id).status_code, 200)
        self.assertEqual(self.entry.parent, noodles)
        self.assertEqual(self.patch(parent_id=None).status_code, 200)
        self.assertIsNone(self.entry.parent)

    def test_rejects_self_descendant_and_missing_parent(self):
        child = make_entry('Pad Thai Jay', 'pad-thai-jay', parent=self.entry)
        for parent_id in (self.entry.id, child.id, 999999, 'nope'):
            with self.subTest(parent_id=parent_id):
                self.assertEqual(self.patch(parent_id=parent_id).status_code, 400)
                self.assertEqual(self.entry.parent, self.thai)

    def test_rename_updates_slug_and_same_name_keeps_it(self):
        self.patch(name='Phat Thai')
        self.assertEqual(self.entry.slug, 'phat-thai')
        self.patch(name='Phat Thai')
        self.assertEqual(self.entry.slug, 'phat-thai')

    def test_can_still_edit_a_preexisting_duplicate(self):
        make_entry('Pad Thai', 'pad-thai-1')
        self.assertEqual(self.patch(name='Pad Thai', history='x').status_code, 200)
        self.assertEqual(self.entry.slug, 'pad-thai')

    def test_description_converts_placeholder(self):
        Encyclopedia.objects.filter(pk=self.entry.pk).update(description='', is_placeholder=True)
        self.patch(description='Now full')
        self.assertFalse(self.entry.is_placeholder)

    def test_cannot_blank_required_fields(self):
        self.assertEqual(self.patch(name='').status_code, 400)
        self.assertEqual(self.patch(description='').status_code, 400)
        self.assertEqual(self.entry.description, 'About Pad Thai')

    def test_invalid_similar_dish_saves_nothing(self):
        response = self.patch(history='changed', similar_dishes_ids=[999999])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.entry.history, '')

    def test_replaces_similar_dishes(self):
        similar = make_entry('Pad See Ew', 'pad-see-ew')
        self.assertEqual(self.patch(similar_dishes_ids=[similar.id, similar.id]).status_code, 200)
        self.assertEqual(list(self.entry.similar_dishes.all()), [similar])
        self.patch(similar_dishes_ids=[])
        self.assertFalse(self.entry.similar_dishes.exists())
