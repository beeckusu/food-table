from django.contrib.auth.models import User
from django.test import TestCase, Client
from django.urls import reverse

from content.models import (
    Encyclopedia, EncyclopediaTag, MenuItem, Recipe, Restaurant, RestaurantDish,
)


def make_entry(name, slug, **kwargs):
    kwargs.setdefault('description', f'{name} description')
    return Encyclopedia.objects.create(name=name, slug=slug, **kwargs)


class EncyclopediaDeleteApiTest(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client = Client()
        self.client.login(username='staff', password='pw')
        self.parent = make_entry('Noodles', 'noodles')
        self.entry = make_entry('Lo Mein', 'lo-mein', parent=self.parent)

    def delete(self, entry=None, client=None):
        entry = entry or self.entry
        return (client or self.client).post(
            reverse('content:api_encyclopedia_delete', kwargs={'entry_id': entry.pk})
        )

    def test_delete_unlinks_dishes_and_recipes(self):
        restaurant = Restaurant.objects.create(name='Spot')
        menu_item = MenuItem.objects.create(restaurant=restaurant, name='Lo Mein', encyclopedia_entry=self.entry)
        dish = RestaurantDish.objects.create(restaurant=restaurant, dish_name='Lo Mein', encyclopedia_entry=self.entry)
        recipe = Recipe.objects.create(
            name='Lo Mein recipe', slug='lo-mein-recipe', description='Toss it.',
            encyclopedia_entry=self.entry,
        )

        response = self.delete()

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Encyclopedia.objects.filter(pk=self.entry.pk).exists())
        for obj in (menu_item, dish, recipe):
            obj.refresh_from_db()
            self.assertIsNone(obj.encyclopedia_entry_id)

    def test_children_move_to_parent_and_redirects_to_parent(self):
        child = make_entry('Beef Lo Mein', 'beef-lo-mein', parent=self.entry)

        response = self.delete()

        child.refresh_from_db()
        self.assertEqual(child.parent_id, self.parent.pk)
        self.assertEqual(
            response.json()['redirect_url'],
            reverse('content:encyclopedia_detail', args=['noodles']),
        )

    def test_top_level_delete_lifts_children_and_redirects_to_list(self):
        child = make_entry('Ramen', 'ramen', parent=self.parent)

        response = self.delete(self.parent)

        child.refresh_from_db()
        self.assertIsNone(child.parent_id)
        self.assertEqual(response.json()['redirect_url'], reverse('content:encyclopedia_list'))

    def test_deletes_tags_and_similar_dish_links(self):
        other = make_entry('Chow Mein', 'chow-mein')
        other.similar_dishes.add(self.entry)
        EncyclopediaTag.objects.create(encyclopedia=self.entry, tag='wok')

        self.delete()

        self.assertFalse(EncyclopediaTag.objects.filter(tag='wok').exists())
        self.assertEqual(other.similar_dishes.count(), 0)

    def test_non_staff_cannot_delete(self):
        User.objects.create_user('user', password='pw')
        client = Client()
        client.login(username='user', password='pw')

        response = self.delete(client=client)

        self.assertNotEqual(response.status_code, 200)
        self.assertTrue(Encyclopedia.objects.filter(pk=self.entry.pk).exists())

    def test_get_not_allowed(self):
        response = self.client.get(
            reverse('content:api_encyclopedia_delete', kwargs={'entry_id': self.entry.pk})
        )
        self.assertEqual(response.status_code, 405)

    def test_unknown_entry_404(self):
        response = self.client.post(
            reverse('content:api_encyclopedia_delete', kwargs={'entry_id': 999999})
        )
        self.assertEqual(response.status_code, 404)

    def test_detail_page_shows_delete_button_only_for_staff(self):
        url = reverse('content:encyclopedia_detail', args=['lo-mein'])
        self.assertContains(self.client.get(url), 'id="deleteEntryBtn"')
        User.objects.create_user('user', password='pw')
        client = Client()
        client.login(username='user', password='pw')
        self.assertNotContains(client.get(url), 'id="deleteEntryBtn"')
