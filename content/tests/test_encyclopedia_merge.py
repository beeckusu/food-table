import json

from django.contrib.auth.models import User
from django.test import TestCase, Client
from django.urls import reverse

from content.models import (
    Encyclopedia, EncyclopediaTag, MenuItem, Recipe, Restaurant, RestaurantDish,
)


def make_entry(name, slug, **kwargs):
    kwargs.setdefault('description', f'{name} description')
    return Encyclopedia.objects.create(name=name, slug=slug, **kwargs)


class EncyclopediaMergeApiTest(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client = Client()
        self.client.login(username='staff', password='pw')
        self.target = make_entry('Red-braised Pork', 'red-braised-pork')
        self.source = make_entry('Red Braised Pork', 'red-braised-pork-2', history='Old history')

    def merge(self, source=None, target=None):
        source = source or self.source
        target = target or self.target
        return self.client.post(
            reverse('content:api_encyclopedia_merge', kwargs={'entry_id': source.pk}),
            json.dumps({'target_id': target.pk}),
            content_type='application/json',
        )

    def test_merge_repoints_links_and_deletes_source(self):
        restaurant = Restaurant.objects.create(name='Spot')
        menu_item = MenuItem.objects.create(restaurant=restaurant, name='Pork', encyclopedia_entry=self.source)
        dish = RestaurantDish.objects.create(restaurant=restaurant, dish_name='Pork', encyclopedia_entry=self.source)
        recipe = Recipe.objects.create(
            name='Pork recipe', slug='pork-recipe', description='Braise it.',
            encyclopedia_entry=self.source,
        )

        response = self.merge()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['target']['slug'], 'red-braised-pork')
        self.assertFalse(Encyclopedia.objects.filter(pk=self.source.pk).exists())
        for obj in (menu_item, dish, recipe):
            obj.refresh_from_db()
            self.assertEqual(obj.encyclopedia_entry_id, self.target.pk)

    def test_merge_fills_blank_fields_without_overwriting(self):
        self.merge()

        self.target.refresh_from_db()
        self.assertEqual(self.target.description, 'Red-braised Pork description')
        self.assertEqual(self.target.history, 'Old history')

    def test_merge_moves_children_tags_and_similar_dishes(self):
        child = make_entry('Child', 'child', parent=self.source)
        other = make_entry('Dongpo Pork', 'dongpo-pork')
        self.source.similar_dishes.add(other, self.target)
        EncyclopediaTag.objects.create(encyclopedia=self.source, tag='pork')
        EncyclopediaTag.objects.create(encyclopedia=self.source, tag='braised')
        EncyclopediaTag.objects.create(encyclopedia=self.target, tag='pork')

        self.merge()

        child.refresh_from_db()
        self.assertEqual(child.parent_id, self.target.pk)
        self.assertEqual(list(self.target.similar_dishes.all()), [other])
        self.assertEqual(
            sorted(self.target.encyclopedia_tags.values_list('tag', flat=True)), ['braised', 'pork']
        )

    def test_merge_into_descendant_does_not_create_cycle(self):
        grandparent = make_entry('Chinese', 'chinese')
        self.source.parent = grandparent
        self.source.save()
        middle = make_entry('Braised', 'braised', parent=self.source)
        self.target.parent = middle
        self.target.save()

        response = self.merge()

        self.assertEqual(response.status_code, 200)
        self.target.refresh_from_db()
        middle.refresh_from_db()
        self.assertEqual(self.target.parent_id, grandparent.pk)
        self.assertEqual(middle.parent_id, self.target.pk)

    def test_merge_adopts_source_parent_when_target_has_none(self):
        parent = make_entry('Chinese', 'chinese')
        self.source.parent = parent
        self.source.save()

        self.merge()

        self.target.refresh_from_db()
        self.assertEqual(self.target.parent_id, parent.pk)

    def test_merge_placeholder_target_takes_source_description(self):
        self.target.is_placeholder = True
        self.target.description = ''
        self.target.save()

        self.merge()

        self.target.refresh_from_db()
        self.assertFalse(self.target.is_placeholder)
        self.assertEqual(self.target.description, 'Red Braised Pork description')

    def test_merge_into_self_rejected(self):
        response = self.merge(target=self.source)

        self.assertEqual(response.status_code, 400)
        self.assertTrue(Encyclopedia.objects.filter(pk=self.source.pk).exists())

    def test_non_staff_cannot_merge(self):
        User.objects.create_user('user', password='pw')
        self.client.login(username='user', password='pw')

        response = self.merge()

        self.assertNotEqual(response.status_code, 200)
        self.assertTrue(Encyclopedia.objects.filter(pk=self.source.pk).exists())
