import json
from django.conf import settings
from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from content.models import MenuItem, Restaurant, RestaurantDish, RestaurantDishReference, Review, ReviewDish
from content.forms import RestaurantForm


def make_restaurant(**kwargs):
    defaults = {'name': 'Test Restaurant', 'city': 'Toronto', 'country': 'Canada'}
    defaults.update(kwargs)
    return Restaurant.objects.create(**defaults)


def make_dish(restaurant, **kwargs):
    defaults = {'dish_name': 'Test Dish', 'status': RestaurantDish.STATUS_WISHLIST}
    defaults.update(kwargs)
    return RestaurantDish.objects.create(restaurant=restaurant, **defaults)


class RestaurantModelTest(TestCase):
    def test_visited_defaults_false(self):
        r = make_restaurant()
        self.assertFalse(r.visited)

    def test_visited_can_be_set(self):
        r = make_restaurant(visited=True)
        self.assertTrue(r.visited)

    def test_str(self):
        r = make_restaurant(name='Ramen Place', city='Toronto', country='Canada')
        self.assertIn('Ramen Place', str(r))


class RestaurantDishModelTest(TestCase):
    def setUp(self):
        self.restaurant = make_restaurant()

    def test_default_status_is_wishlist(self):
        dish = RestaurantDish.objects.create(restaurant=self.restaurant, dish_name='Ramen')
        self.assertEqual(dish.status, RestaurantDish.STATUS_WISHLIST)

    def test_status_choices_exist(self):
        self.assertIn(RestaurantDish.STATUS_HAD, dict(RestaurantDish.STATUS_CHOICES))
        self.assertIn(RestaurantDish.STATUS_WISHLIST, dict(RestaurantDish.STATUS_CHOICES))

    def test_str(self):
        dish = make_dish(self.restaurant, dish_name='Pho', status=RestaurantDish.STATUS_HAD)
        self.assertIn('Pho', str(dish))
        self.assertIn(self.restaurant.name, str(dish))

    def test_cascade_delete(self):
        dish = make_dish(self.restaurant)
        self.restaurant.delete()
        self.assertFalse(RestaurantDish.objects.filter(pk=dish.pk).exists())


class RestaurantListViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('viewer', password='pw')
        self.client = Client()
        self.client.login(username='viewer', password='pw')
        self.url = reverse('content:restaurant_list')
        make_restaurant(name='Visited Place', visited=True)
        make_restaurant(name='Not Visited', visited=False)

    def test_list_shows_all(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['restaurants'].count(), 2)

    def test_filter_visited(self):
        response = self.client.get(self.url + '?visited=1')
        self.assertEqual(response.status_code, 200)
        for r in response.context['restaurants']:
            self.assertTrue(r.visited)

    def test_filter_not_visited(self):
        response = self.client.get(self.url + '?visited=0')
        self.assertEqual(response.status_code, 200)
        for r in response.context['restaurants']:
            self.assertFalse(r.visited)

    def test_context_counts(self):
        response = self.client.get(self.url)
        self.assertEqual(response.context['visited_count'], 1)
        self.assertEqual(response.context['wishlist_count'], 1)
        self.assertEqual(response.context['total_count'], 2)


class RestaurantListSearchTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('searcher', password='pw')
        self.client = Client()
        self.client.login(username='searcher', password='pw')
        self.url = reverse('content:restaurant_list')

    def test_search_by_name_prefix(self):
        make_restaurant(name='Ramen House', city='Toronto', visited=True)
        make_restaurant(name='Pizza Place', city='Vancouver', visited=False)

        response = self.client.get(self.url, {'q': 'Ram'})

        self.assertEqual(response.status_code, 200)
        names = [r.name for r in response.context['restaurants']]
        self.assertIn('Ramen House', names)
        self.assertNotIn('Pizza Place', names)

    def test_search_ignores_accents_in_data(self):
        make_restaurant(name='Café Crème')
        names = [r.name for r in self.client.get(self.url, {'q': 'cafe'}).context['restaurants']]
        self.assertEqual(names, ['Café Crème'])

    def test_search_ignores_accents_in_query(self):
        make_restaurant(name='Cafe Creme')
        names = [r.name for r in self.client.get(self.url, {'q': 'café'}).context['restaurants']]
        self.assertEqual(names, ['Cafe Creme'])

    def test_accent_match_not_hidden_by_full_text_hit(self):
        make_restaurant(name='Cafe Nord')
        make_restaurant(name='Café Sud')
        names = sorted(r.name for r in self.client.get(self.url, {'q': 'cafe'}).context['restaurants'])
        self.assertEqual(names, ['Cafe Nord', 'Café Sud'])

    def test_search_by_city_ignores_accents(self):
        make_restaurant(name='Bagel Shop', city='Montréal')
        make_restaurant(name='Pizza Place', city='Vancouver')
        names = [r.name for r in self.client.get(self.url, {'q': 'montreal'}).context['restaurants']]
        self.assertEqual(names, ['Bagel Shop'])

    def test_search_by_city(self):
        make_restaurant(name='Ramen House', city='Toronto')
        make_restaurant(name='Pizza Place', city='Vancouver')

        response = self.client.get(self.url, {'q': 'Vancouver'})

        names = [r.name for r in response.context['restaurants']]
        self.assertEqual(names, ['Pizza Place'])

    def test_search_composes_with_visited_filter(self):
        make_restaurant(name='Ramen House', city='Toronto', visited=True)
        make_restaurant(name='Ramen Spot', city='Toronto', visited=False)

        response = self.client.get(self.url, {'q': 'Ramen', 'visited': '1'})

        names = [r.name for r in response.context['restaurants']]
        self.assertEqual(names, ['Ramen House'])

    def test_search_with_no_matches_returns_empty(self):
        make_restaurant(name='Ramen House', city='Toronto')

        response = self.client.get(self.url, {'q': 'Nonexistent'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['restaurants']), [])

    def test_query_with_tsquery_special_characters_does_not_500(self):
        make_restaurant(name='Cheese & Crackers', city='Toronto')

        for special_query in ['chee & se', 'chee | se', 'chee:se', "chee's", '(chee)', 'chee!']:
            response = self.client.get(self.url, {'q': special_query})
            self.assertEqual(response.status_code, 200, msg=f'query={special_query!r}')

    def test_empty_query_returns_all(self):
        make_restaurant(name='Ramen House')
        make_restaurant(name='Pizza Place')

        response = self.client.get(self.url, {'q': ''})

        self.assertEqual(response.context['restaurants'].count(), 2)

    def test_query_echoed_into_context(self):
        response = self.client.get(self.url, {'q': 'Ramen'})
        self.assertEqual(response.context['query'], 'Ramen')


class RestaurantDetailViewTest(TestCase):
    def setUp(self):
        User.objects.create_user('viewer', password='pw')
        self.client = Client()
        self.client.login(username='viewer', password='pw')
        self.restaurant = make_restaurant()
        self.url = reverse('content:restaurant_detail', kwargs={'pk': self.restaurant.pk})

    def test_detail_requires_login(self):
        response = Client().get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response['Location'].startswith(settings.LOGIN_URL))

    def test_detail_renders(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.restaurant.name)

    def test_dishes_split_by_status(self):
        make_dish(self.restaurant, dish_name='Had dish', status=RestaurantDish.STATUS_HAD)
        make_dish(self.restaurant, dish_name='Wishlist dish', status=RestaurantDish.STATUS_WISHLIST)
        response = self.client.get(self.url)
        self.assertEqual(len(response.context['dishes_had']), 1)
        self.assertEqual(len(response.context['dishes_wishlist']), 1)


class RestaurantToggleVisitedTest(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client = Client()
        self.client.login(username='staff', password='pw')
        self.restaurant = make_restaurant(visited=False)
        self.url = reverse('content:restaurant_toggle_visited', kwargs={'pk': self.restaurant.pk})

    def test_toggle_to_visited(self):
        self.client.post(self.url)
        self.restaurant.refresh_from_db()
        self.assertTrue(self.restaurant.visited)

    def test_toggle_back(self):
        self.restaurant.visited = True
        self.restaurant.save()
        self.client.post(self.url)
        self.restaurant.refresh_from_db()
        self.assertFalse(self.restaurant.visited)

    def test_requires_staff(self):
        non_staff = User.objects.create_user('user', password='pw')
        c = Client()
        c.login(username='user', password='pw')
        response = c.post(self.url)
        self.assertEqual(response.status_code, 403)
        self.restaurant.refresh_from_db()
        self.assertFalse(self.restaurant.visited)


class RestaurantDishCRUDTest(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client = Client()
        self.client.login(username='staff', password='pw')
        self.restaurant = make_restaurant()

    def test_create_had_dish(self):
        url = reverse('content:restaurant_dish_create', kwargs={'pk': self.restaurant.pk})
        self.client.post(url, {'dish_name': 'Ramen', 'status': 'had', 'notes': ''})
        self.assertTrue(RestaurantDish.objects.filter(restaurant=self.restaurant, dish_name='Ramen', status='had').exists())

    def test_create_wishlist_dish_with_source(self):
        url = reverse('content:restaurant_dish_create', kwargs={'pk': self.restaurant.pk})
        self.client.post(url, {
            'dish_name': 'Tonkotsu', 'status': 'wishlist',
            'ref_source': 'friend', 'ref_source_detail': '', 'notes': ''
        })
        dish = RestaurantDish.objects.get(restaurant=self.restaurant, dish_name='Tonkotsu')
        self.assertEqual(dish.references.first().source, 'friend')

    def test_create_wishlist_dish_with_source_detail(self):
        url = reverse('content:restaurant_dish_create', kwargs={'pk': self.restaurant.pk})
        self.client.post(url, {
            'dish_name': 'Tonkotsu', 'status': 'wishlist',
            'ref_source': 'Instagram', 'ref_source_detail': 'https://www.instagram.com/p/abc123/', 'notes': ''
        })
        dish = RestaurantDish.objects.get(restaurant=self.restaurant, dish_name='Tonkotsu')
        self.assertEqual(dish.references.first().source_detail, 'https://www.instagram.com/p/abc123/')

    def test_create_wishlist_dish_with_multiple_references(self):
        url = reverse('content:restaurant_dish_create', kwargs={'pk': self.restaurant.pk})
        self.client.post(url, {
            'dish_name': 'Tonkotsu', 'status': 'wishlist',
            'ref_source': ['friend', 'Instagram'],
            'ref_source_detail': ['', 'https://www.instagram.com/p/abc123/'],
            'notes': ''
        })
        dish = RestaurantDish.objects.get(restaurant=self.restaurant, dish_name='Tonkotsu')
        self.assertEqual(dish.references.count(), 2)

    def test_delete_dish(self):
        dish = make_dish(self.restaurant)
        url = reverse('content:restaurant_dish_delete', kwargs={'pk': self.restaurant.pk, 'dish_pk': dish.pk})
        self.client.post(url)
        self.assertFalse(RestaurantDish.objects.filter(pk=dish.pk).exists())

    def test_update_dish(self):
        dish = make_dish(self.restaurant, dish_name='Old Name')
        url = reverse('content:restaurant_dish_update', kwargs={'pk': self.restaurant.pk, 'dish_pk': dish.pk})
        self.client.post(url, {'dish_name': 'New Name', 'status': 'wishlist', 'notes': ''})
        dish.refresh_from_db()
        self.assertEqual(dish.dish_name, 'New Name')

    def test_update_dish_sets_reference(self):
        dish = make_dish(self.restaurant, dish_name='Ramen')
        url = reverse('content:restaurant_dish_update', kwargs={'pk': self.restaurant.pk, 'dish_pk': dish.pk})
        self.client.post(url, {
            'dish_name': 'Ramen', 'status': 'wishlist',
            'ref_source': 'Instagram', 'ref_source_detail': 'https://www.instagram.com/p/xyz789/', 'notes': ''
        })
        ref = dish.references.first()
        self.assertEqual(ref.source_detail, 'https://www.instagram.com/p/xyz789/')

    def test_update_dish_replaces_references(self):
        dish = make_dish(self.restaurant, dish_name='Ramen')
        RestaurantDishReference.objects.create(dish=dish, source='old', source_detail='')
        url = reverse('content:restaurant_dish_update', kwargs={'pk': self.restaurant.pk, 'dish_pk': dish.pk})
        self.client.post(url, {
            'dish_name': 'Ramen', 'status': 'wishlist',
            'ref_source': 'new', 'ref_source_detail': '', 'notes': ''
        })
        self.assertEqual(dish.references.count(), 1)
        self.assertEqual(dish.references.first().source, 'new')


class RestaurantDishMarkTriedTest(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client = Client()
        self.client.login(username='staff', password='pw')
        self.restaurant = make_restaurant()
        self.dish = make_dish(self.restaurant, status=RestaurantDish.STATUS_WISHLIST)

    def test_mark_tried_flips_status(self):
        url = reverse('content:restaurant_dish_mark_tried', kwargs={'pk': self.restaurant.pk, 'dish_pk': self.dish.pk})
        self.client.post(url)
        self.dish.refresh_from_db()
        self.assertEqual(self.dish.status, RestaurantDish.STATUS_HAD)


class RestaurantCreateViewTest(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client = Client()
        self.client.login(username='staff', password='pw')
        self.url = reverse('content:restaurant_create')

    def test_get_renders(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)

    def _base_formset_data(self):
        return {
            'had-TOTAL_FORMS': '1', 'had-INITIAL_FORMS': '0', 'had-MIN_NUM_FORMS': '0', 'had-MAX_NUM_FORMS': '1000',
            'had-0-dish_name': '', 'had-0-notes': '', 'had-0-DELETE': '',
            'wishlist-TOTAL_FORMS': '1', 'wishlist-INITIAL_FORMS': '0', 'wishlist-MIN_NUM_FORMS': '0', 'wishlist-MAX_NUM_FORMS': '1000',
            'wishlist-0-dish_name': '', 'wishlist-0-source': '', 'wishlist-0-source_detail': '', 'wishlist-0-notes': '', 'wishlist-0-DELETE': '',
        }

    def test_create_restaurant_basic(self):
        data = {'name': 'New Place', 'street_address': '', 'city': 'Toronto', 'province': '', 'country': 'Canada', 'postal_code': ''}
        data.update(self._base_formset_data())
        self.client.post(self.url, data)
        self.assertTrue(Restaurant.objects.filter(name='New Place').exists())

    def test_create_restaurant_with_dishes(self):
        data = {'name': 'Dish Place', 'street_address': '', 'city': '', 'province': '', 'country': '', 'postal_code': ''}
        data.update(self._base_formset_data())
        data.update({
            'had-TOTAL_FORMS': '2',
            'had-0-dish_name': 'Ramen', 'had-0-notes': '', 'had-0-DELETE': '',
            'had-1-dish_name': '', 'had-1-notes': '', 'had-1-DELETE': '',
            'wishlist-TOTAL_FORMS': '2',
            'wishlist-0-dish_name': 'Tonkotsu', 'wishlist-0-source': 'Instagram',
            'wishlist-0-source_detail': 'https://www.instagram.com/p/abc123/', 'wishlist-0-notes': '', 'wishlist-0-DELETE': '',
            'wishlist-1-dish_name': '', 'wishlist-1-source': '', 'wishlist-1-source_detail': '', 'wishlist-1-notes': '', 'wishlist-1-DELETE': '',
        })
        self.client.post(self.url, data)
        restaurant = Restaurant.objects.get(name='Dish Place')
        self.assertTrue(restaurant.dishes.filter(dish_name='Ramen', status='had').exists())
        wishlist_dish = restaurant.dishes.get(dish_name='Tonkotsu', status='wishlist')
        ref = wishlist_dish.references.first()
        self.assertEqual(ref.source, 'Instagram')
        self.assertEqual(ref.source_detail, 'https://www.instagram.com/p/abc123/')


def _review_payload(restaurant_name='Test Place', dishes=None):
    if dishes is None:
        dishes = [{'name': 'Ramen', 'rating': 80}]
    return {
        'basicInfo': {
            'visitDate': '2024-06-01',
            'entryTime': '18:00',
            'partySize': '2',
        },
        'restaurant': {'mode': 'search', 'name': restaurant_name},
        'rating': {'overall': 75, 'title': '', 'notes': '', 'images': []},
        'dishes': dishes,
    }


class ReviewCreateDishTrackingTest(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client = Client()
        self.client.login(username='staff', password='pw')
        self.url = reverse('content:api_review_create')

    def _post(self, payload):
        return self.client.post(
            self.url,
            data=json.dumps(payload),
            content_type='application/json',
        )

    def test_creates_had_dish_record(self):
        response = self._post(_review_payload())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            RestaurantDish.objects.filter(
                dish_name='Ramen',
                status=RestaurantDish.STATUS_HAD,
            ).exists()
        )

    def test_creates_had_dish_for_each_review_dish(self):
        payload = _review_payload(dishes=[
            {'name': 'Ramen', 'rating': 80},
            {'name': 'Gyoza', 'rating': 70},
        ])
        self._post(payload)
        restaurant = Restaurant.objects.get(name='Test Place')
        self.assertEqual(restaurant.dishes.filter(status=RestaurantDish.STATUS_HAD).count(), 2)

    def test_had_dish_linked_to_review(self):
        response = self._post(_review_payload())
        data = json.loads(response.content)
        dish = RestaurantDish.objects.get(dish_name='Ramen', status=RestaurantDish.STATUS_HAD)
        self.assertEqual(dish.review_id, data['review_id'])

    def test_promotes_existing_wishlist_dish(self):
        restaurant = Restaurant.objects.create(name='Test Place', visited=True)
        wishlist_dish = RestaurantDish.objects.create(
            restaurant=restaurant,
            dish_name='Ramen',
            status=RestaurantDish.STATUS_WISHLIST,
        )
        self._post(_review_payload())
        wishlist_dish.refresh_from_db()
        self.assertEqual(wishlist_dish.status, RestaurantDish.STATUS_HAD)
        self.assertIsNotNone(wishlist_dish.review_id)
        # No duplicate created
        self.assertEqual(RestaurantDish.objects.filter(dish_name='Ramen').count(), 1)


class RestaurantPopUpModelTest(TestCase):
    def test_is_pop_up_defaults_false(self):
        r = make_restaurant()
        self.assertFalse(r.is_pop_up)
        self.assertEqual(r.website, '')

    def test_pop_up_skips_geocoding(self):
        r = Restaurant.objects.create(
            name='Mystery Pop-Up',
            is_pop_up=True,
            website='https://example.com',
            street_address='123 Nowhere St',
            city='Toronto',
        )
        self.assertIsNone(r.latitude)
        self.assertIsNone(r.longitude)


class RestaurantFormPopUpTest(TestCase):
    def _data(self, **overrides):
        data = {
            'name': 'Pop-Up Place', 'street_address': '', 'city': '', 'province': '',
            'country': '', 'postal_code': '', 'google_place_id': '', 'is_pop_up': False, 'website': '',
        }
        data.update(overrides)
        return data

    def test_valid_without_website_when_not_pop_up(self):
        form = RestaurantForm(data=self._data())
        self.assertTrue(form.is_valid(), form.errors)

    def test_invalid_when_pop_up_without_website(self):
        form = RestaurantForm(data=self._data(is_pop_up=True))
        self.assertFalse(form.is_valid())
        self.assertIn('website', form.errors)

    def test_valid_when_pop_up_with_website(self):
        form = RestaurantForm(data=self._data(is_pop_up=True, website='https://example.com'))
        self.assertTrue(form.is_valid(), form.errors)


class RestaurantCreateViewPopUpTest(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client = Client()
        self.client.login(username='staff', password='pw')
        self.url = reverse('content:restaurant_create')

    def _base_formset_data(self):
        return {
            'had-TOTAL_FORMS': '1', 'had-INITIAL_FORMS': '0', 'had-MIN_NUM_FORMS': '0', 'had-MAX_NUM_FORMS': '1000',
            'had-0-dish_name': '', 'had-0-notes': '', 'had-0-DELETE': '',
            'wishlist-TOTAL_FORMS': '1', 'wishlist-INITIAL_FORMS': '0', 'wishlist-MIN_NUM_FORMS': '0', 'wishlist-MAX_NUM_FORMS': '1000',
            'wishlist-0-dish_name': '', 'wishlist-0-source': '', 'wishlist-0-source_detail': '', 'wishlist-0-notes': '', 'wishlist-0-DELETE': '',
        }

    def test_create_pop_up_with_website(self):
        data = {
            'name': 'Taco Truck', 'street_address': '', 'city': '', 'province': '', 'country': '', 'postal_code': '',
            'is_pop_up': 'on', 'website': 'https://tacotruck.example.com',
        }
        data.update(self._base_formset_data())
        self.client.post(self.url, data)
        restaurant = Restaurant.objects.get(name='Taco Truck')
        self.assertTrue(restaurant.is_pop_up)
        self.assertEqual(restaurant.website, 'https://tacotruck.example.com')

    def test_create_pop_up_without_website_fails_validation(self):
        data = {
            'name': 'No Website Truck', 'street_address': '', 'city': '', 'province': '', 'country': '', 'postal_code': '',
            'is_pop_up': 'on', 'website': '',
        }
        data.update(self._base_formset_data())
        self.client.post(self.url, data)
        self.assertFalse(Restaurant.objects.filter(name='No Website Truck').exists())


class RestaurantUpdateViewPopUpTest(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client = Client()
        self.client.login(username='staff', password='pw')
        self.restaurant = make_restaurant(name='Soon Pop-Up', street_address='', city='', country='')
        self.url = reverse('content:restaurant_edit', kwargs={'pk': self.restaurant.pk})

    def test_update_to_pop_up_with_website(self):
        self.client.post(self.url, {
            'name': 'Soon Pop-Up', 'street_address': '', 'city': '', 'province': '', 'country': '', 'postal_code': '',
            'is_pop_up': 'on', 'website': 'https://example.com',
        })
        self.restaurant.refresh_from_db()
        self.assertTrue(self.restaurant.is_pop_up)
        self.assertEqual(self.restaurant.website, 'https://example.com')

    def test_update_to_pop_up_without_website_is_rejected(self):
        self.client.post(self.url, {
            'name': 'Soon Pop-Up', 'street_address': '', 'city': '', 'province': '', 'country': '', 'postal_code': '',
            'is_pop_up': 'on', 'website': '',
        })
        self.restaurant.refresh_from_db()
        self.assertFalse(self.restaurant.is_pop_up)
        self.assertEqual(self.restaurant.website, '')


class RestaurantUpdateMergeMenuItemTest(TestCase):
    """Merging a restaurant must carry its MenuItems over (ReviewDish.menu_item is PROTECT)."""

    def setUp(self):
        from datetime import date, time
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client = Client()
        self.client.login(username='staff', password='pw')
        self.target = make_restaurant(name='Bank Bao', street_address='1 Main St')
        self.source = make_restaurant(name='Bank Bao Typo', street_address='')
        self.review = Review.objects.create(
            restaurant=self.source, visit_date=date(2026, 7, 3), entry_time=time(18, 30),
            party_size=2, rating=80, created_by=self.staff,
        )
        self.url = reverse('content:restaurant_edit', kwargs={'pk': self.source.pk})

    def _merge(self):
        self.client.post(self.url, {
            'name': 'Bank Bao', 'street_address': '1 Main St', 'city': '', 'province': '', 'country': '', 'postal_code': '',
        })

    def test_merge_moves_menu_items(self):
        item = MenuItem.objects.create(restaurant=self.source, name='5 Spice')
        ReviewDish.objects.create(review=self.review, menu_item=item)
        self._merge()
        self.assertFalse(Restaurant.objects.filter(pk=self.source.pk).exists())
        item.refresh_from_db()
        self.assertEqual(item.restaurant, self.target)

    def test_merge_folds_duplicate_menu_items(self):
        existing = MenuItem.objects.create(restaurant=self.target, name='BB Fried Chicken')
        dup = MenuItem.objects.create(restaurant=self.source, name='bb fried chicken')
        dish = ReviewDish.objects.create(review=self.review, menu_item=dup)
        self._merge()
        self.assertFalse(MenuItem.objects.filter(pk=dup.pk).exists())
        dish.refresh_from_db()
        self.assertEqual(dish.menu_item, existing)


class RestaurantChainModelTest(TestCase):
    def test_is_chain_false_for_unique_name(self):
        r = make_restaurant(name='Solo Spot')
        self.assertFalse(r.is_chain)
        self.assertEqual(list(r.chain_locations), [])

    def test_is_chain_true_when_name_shared(self):
        r1 = make_restaurant(name='Big Chain', street_address='1 First St')
        r2 = make_restaurant(name='Big Chain', street_address='2 Second St')
        self.assertTrue(r1.is_chain)
        self.assertTrue(r2.is_chain)

    def test_chain_locations_excludes_self(self):
        r1 = make_restaurant(name='Big Chain', street_address='1 First St')
        r2 = make_restaurant(name='Big Chain', street_address='2 Second St')
        self.assertEqual(list(r1.chain_locations), [r2])
        self.assertEqual(list(r2.chain_locations), [r1])

    def test_three_locations_all_see_each_other(self):
        r1 = make_restaurant(name='Big Chain', street_address='1 First St')
        r2 = make_restaurant(name='Big Chain', street_address='2 Second St')
        r3 = make_restaurant(name='Big Chain', street_address='3 Third St')
        self.assertEqual(set(r1.chain_locations), {r2, r3})


class RestaurantChainDetailViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('viewer', password='pw')
        self.client = Client()
        self.client.login(username='viewer', password='pw')

    def test_no_chain_section_when_only_location(self):
        restaurant = make_restaurant(name='Lonely Place')
        url = reverse('content:restaurant_detail', kwargs={'pk': restaurant.pk})
        response = self.client.get(url)
        self.assertNotContains(response, 'Other Locations')

    def test_chain_section_lists_sibling_locations(self):
        r1 = make_restaurant(name='Big Chain', street_address='1 First St', city='Toronto')
        r2 = make_restaurant(name='Big Chain', street_address='2 Second St', city='Ottawa')
        url = reverse('content:restaurant_detail', kwargs={'pk': r1.pk})
        response = self.client.get(url)
        self.assertContains(response, 'Other Locations')
        self.assertContains(response, 'Ottawa')
        self.assertEqual(list(response.context['chain_locations']), [r2])


class RestaurantChainListViewTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('viewer', password='pw')
        self.client = Client()
        self.client.login(username='viewer', password='pw')
        self.url = reverse('content:restaurant_list')

    def test_chain_badge_shown_for_shared_name(self):
        make_restaurant(name='Big Chain', street_address='1 First St')
        make_restaurant(name='Big Chain', street_address='2 Second St')
        response = self.client.get(self.url)
        self.assertContains(response, 'Chain')

    def test_no_chain_badge_for_unique_name(self):
        make_restaurant(name='Solo Spot')
        response = self.client.get(self.url)
        self.assertNotContains(response, 'Chain')


class RestaurantListCityFilterTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('citizen', password='pw')
        self.client = Client()
        self.client.login(username='citizen', password='pw')
        self.url = reverse('content:restaurant_list')

    def names(self, params):
        return sorted(r.name for r in self.client.get(self.url, params).context['restaurants'])

    def test_filters_to_city(self):
        make_restaurant(name='Ramen House', city='Toronto')
        make_restaurant(name='Pizza Place', city='Vancouver')
        self.assertEqual(self.names({'city': 'Toronto'}), ['Ramen House'])

    def test_ignores_accents_case_and_whitespace(self):
        make_restaurant(name='Bagel Shop', city='Montréal')
        make_restaurant(name='Smoked Meat', city='montreal ')
        make_restaurant(name='Pizza Place', city='Vancouver')
        self.assertEqual(self.names({'city': 'MONTREAL'}), ['Bagel Shop', 'Smoked Meat'])
        self.assertEqual(self.names({'city': 'Montréal'}), ['Bagel Shop', 'Smoked Meat'])

    def test_partial_city_does_not_match(self):
        make_restaurant(name='Ramen House', city='Toronto')
        self.assertEqual(self.names({'city': 'Tor'}), [])

    def test_empty_city_returns_all(self):
        make_restaurant(name='Ramen House', city='Toronto')
        make_restaurant(name='Pizza Place', city='Vancouver')
        self.assertEqual(self.names({'city': ''}), ['Pizza Place', 'Ramen House'])

    def test_combines_with_visited_and_search(self):
        make_restaurant(name='Ramen House', city='Toronto', visited=True)
        make_restaurant(name='Ramen Bar', city='Toronto', visited=False)
        make_restaurant(name='Sushi Spot', city='Toronto', visited=True)
        make_restaurant(name='Ramen Stall', city='Vancouver', visited=True)
        self.assertEqual(self.names({'city': 'Toronto', 'visited': '1'}), ['Ramen House', 'Sushi Spot'])
        self.assertEqual(self.names({'city': 'Toronto', 'q': 'ramen'}), ['Ramen Bar', 'Ramen House'])

    def test_city_options_collapse_variants_and_skip_blank(self):
        make_restaurant(name='A', city='Toronto')
        make_restaurant(name='B', city='toronto ')
        make_restaurant(name='C', city='Montréal')
        make_restaurant(name='D', city='')
        options = self.client.get(self.url).context['city_options']
        self.assertEqual([(o['key'], o['count']) for o in options], [('montreal', 1), ('toronto', 2)])

    def test_city_options_respect_visited_tab(self):
        make_restaurant(name='A', city='Toronto', visited=True)
        make_restaurant(name='B', city='Vancouver', visited=False)
        options = self.client.get(self.url, {'visited': '1'}).context['city_options']
        self.assertEqual([o['label'] for o in options], ['Toronto'])

    def test_selected_option_matches_unaccented_param(self):
        make_restaurant(name='Bagel Shop', city='Montréal')
        make_restaurant(name='Pizza Place', city='Vancouver')
        response = self.client.get(self.url, {'city': 'montreal'})
        self.assertEqual(response.context['city_filter'], 'montreal')
        selected = [o['label'] for o in response.context['city_options'] if o['selected']]
        self.assertEqual(selected, ['Montréal'])

    def test_map_respects_city(self):
        make_restaurant(name='Ramen House', city='Toronto', latitude=43.6, longitude=-79.4)
        make_restaurant(name='Pizza Place', city='Vancouver', latitude=49.2, longitude=-123.1)
        map_names = [r['name'] for r in self.client.get(self.url, {'city': 'Toronto'}).context['map_restaurants']]
        self.assertEqual(map_names, ['Ramen House'])

    def test_links_keep_city(self):
        make_restaurant(name='Ramen House', city='Toronto')
        response = self.client.get(self.url, {'city': 'Toronto', 'sort': 'name'})
        self.assertContains(response, '?visited=1&city=Toronto&amp;sort=name')
        self.assertContains(response, '?sort=excitement_max&city=Toronto')

    def test_empty_state_names_city(self):
        make_restaurant(name='Ramen House', city='Toronto')
        self.assertContains(self.client.get(self.url, {'city': 'Ottawa'}), 'No restaurants in Ottawa')


class RestaurantListCountryFilterTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('traveller', password='pw')
        self.client = Client()
        self.client.login(username='traveller', password='pw')
        self.url = reverse('content:restaurant_list')
        make_restaurant(name='Ramen House', city='Toronto', country='Canada')
        make_restaurant(name='Bagel Shop', city='Montréal', country='canada ')
        make_restaurant(name='Taco Stand', city='Mexico City', country='México')

    def names(self, params):
        return sorted(r.name for r in self.client.get(self.url, params).context['restaurants'])

    def test_filters_to_country_ignoring_case_and_whitespace(self):
        self.assertEqual(self.names({'country': 'CANADA'}), ['Bagel Shop', 'Ramen House'])

    def test_country_ignores_accents(self):
        self.assertEqual(self.names({'country': 'mexico'}), ['Taco Stand'])

    def test_combines_with_city(self):
        self.assertEqual(self.names({'country': 'Canada', 'city': 'Toronto'}), ['Ramen House'])
        self.assertEqual(self.names({'country': 'Mexico', 'city': 'Toronto'}), [])

    def test_city_options_narrow_to_country(self):
        options = self.client.get(self.url, {'country': 'Canada'}).context['city_options']
        self.assertEqual([o['label'] for o in options], ['Montréal', 'Toronto'])

    def test_country_options_ignore_selected_city(self):
        response = self.client.get(self.url, {'country': 'Canada', 'city': 'Toronto'})
        options = response.context['country_options']
        self.assertEqual([(o['key'], o['count']) for o in options], [('canada', 2), ('mexico', 1)])
        self.assertEqual([o['key'] for o in options if o['selected']], ['canada'])

    def test_map_respects_country(self):
        Restaurant.objects.update(latitude=1.0, longitude=1.0)
        map_names = [r['name'] for r in self.client.get(self.url, {'country': 'Mexico'}).context['map_restaurants']]
        self.assertEqual(map_names, ['Taco Stand'])

    def test_empty_state_names_location(self):
        response = self.client.get(self.url, {'country': 'Canada', 'city': 'Ottawa'})
        self.assertContains(response, 'No restaurants in Ottawa, Canada')
