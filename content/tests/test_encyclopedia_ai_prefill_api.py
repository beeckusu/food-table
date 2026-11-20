import json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from content.services.ai_service import AIServiceError
from content.views.encyclopedia_ai_prefill_api import (
    _SYSTEM_PROMPT,
    _clean_similar_dishes,
    strip_leading_culture,
)


class StripLeadingCultureTest(SimpleTestCase):
    def test_strips_nationality(self):
        self.assertEqual(strip_leading_culture('Trinidadian Pelau Chicken'), 'Pelau Chicken')

    def test_case_insensitive(self):
        self.assertEqual(strip_leading_culture('jamaican Jerk Chicken'), 'Jerk Chicken')

    def test_directional_and_multi_word_prefixes(self):
        self.assertEqual(strip_leading_culture('South Indian Dosa'), 'Dosa')
        self.assertEqual(strip_leading_culture('Northern Thai Khao Soi'), 'Khao Soi')
        self.assertEqual(strip_leading_culture('Puerto Rican Mofongo'), 'Mofongo')
        self.assertEqual(strip_leading_culture('West African Jollof Rice'), 'Jollof Rice')

    def test_style_suffix(self):
        self.assertEqual(strip_leading_culture('Cantonese-style Char Siu'), 'Char Siu')

    def test_leaves_unprefixed_names(self):
        self.assertEqual(strip_leading_culture('Tantanmen'), 'Tantanmen')
        self.assertEqual(strip_leading_culture('Thaiwanese Noodles'), 'Thaiwanese Noodles')

    def test_culture_word_alone_is_kept(self):
        self.assertEqual(strip_leading_culture('Thai'), 'Thai')

    def test_established_names_are_kept(self):
        self.assertEqual(strip_leading_culture('French Toast'), 'French Toast')
        self.assertEqual(strip_leading_culture('Swedish Meatballs'), 'Swedish Meatballs')
        self.assertEqual(strip_leading_culture('Korean BBQ'), 'Korean BBQ')

    def test_names_starting_with_established_name_are_kept(self):
        self.assertEqual(strip_leading_culture('Italian Beef Sandwich'), 'Italian Beef Sandwich')
        self.assertEqual(
            strip_leading_culture('Belgian Waffle with Meat Toppings'),
            'Belgian Waffle with Meat Toppings',
        )

    def test_established_name_prefix_needs_word_boundary(self):
        self.assertEqual(strip_leading_culture('Italian Beefsteak'), 'Beefsteak')


class CleanSimilarDishesTest(SimpleTestCase):
    def test_cleans_each_entry(self):
        self.assertEqual(
            _clean_similar_dishes('Trinidadian Pelau Chicken, Jerk Pork, South Indian Dosa'),
            'Pelau Chicken, Jerk Pork, Dosa',
        )

    def test_drops_duplicates_and_empties(self):
        self.assertEqual(
            _clean_similar_dishes('Jamaican Jerk Chicken, jerk chicken, , Pelau'),
            'Jerk Chicken, Pelau',
        )


class EncyclopediaAIPrefillApiViewTest(TestCase):
    def setUp(self):
        User.objects.create_user('staff', password='pw', is_staff=True)
        User.objects.create_user('regular', password='pw', is_staff=False)
        self.client = Client()
        self.url = reverse('content:api_encyclopedia_ai_prefill')

    def post(self, body):
        return self.client.post(self.url, data=json.dumps(body), content_type='application/json')

    def test_requires_login(self):
        self.assertNotEqual(self.post({'dish_name': 'Jerk Chicken'}).status_code, 200)

    def test_requires_staff(self):
        self.client.login(username='regular', password='pw')
        self.assertNotEqual(self.post({'dish_name': 'Jerk Chicken'}).status_code, 200)

    def test_empty_and_too_long_names_rejected(self):
        self.client.login(username='staff', password='pw')
        self.assertEqual(self.post({'dish_name': '  '}).status_code, 400)
        self.assertEqual(self.post({'dish_name': 'x' * 201}).status_code, 400)

    @patch('content.views.encyclopedia_ai_prefill_api.generate_text')
    def test_ai_service_error_returns_503(self, mock_generate_text):
        mock_generate_text.side_effect = AIServiceError('boom')
        self.client.login(username='staff', password='pw')
        self.assertEqual(self.post({'dish_name': 'Jerk Chicken'}).status_code, 503)

    @patch('content.views.encyclopedia_ai_prefill_api.generate_text')
    def test_malformed_json_returns_503(self, mock_generate_text):
        mock_generate_text.return_value = 'not json at all'
        self.client.login(username='staff', password='pw')
        self.assertEqual(self.post({'dish_name': 'Jerk Chicken'}).status_code, 503)

    def test_prompt_forbids_culture_prefixes(self):
        self.assertIn('Pelau Chicken', _SYSTEM_PROMPT)
        self.assertIn('Never prefix a dish name with a nationality', _SYSTEM_PROMPT)

    @patch('content.views.encyclopedia_ai_prefill_api.generate_text')
    def test_similar_dishes_string_is_cleaned(self, mock_generate_text):
        mock_generate_text.return_value = json.dumps({
            'name': 'Jamaican Jerk Chicken',
            'similar_dishes_globally': 'Trinidadian Pelau Chicken, Jerk Pork, South Indian Dosa',
        })
        self.client.login(username='staff', password='pw')
        response = self.post({'dish_name': 'Jamaican Jerk Chicken'})
        self.assertEqual(response.status_code, 200, response.content)
        fields = response.json()['fields']
        self.assertEqual(fields['similar_dishes_globally'], 'Pelau Chicken, Jerk Pork, Dosa')
        # The entry's own name is not touched.
        self.assertEqual(fields['name'], 'Jamaican Jerk Chicken')

    @patch('content.views.encyclopedia_ai_prefill_api.generate_text')
    def test_similar_dishes_list_is_cleaned(self, mock_generate_text):
        mock_generate_text.return_value = json.dumps({
            'similar_dishes_globally': ['Trinidadian Pelau Chicken', 'Haitian Griot'],
        })
        self.client.login(username='staff', password='pw')
        response = self.post({'dish_name': 'Jamaican Jerk Chicken'})
        self.assertEqual(response.json()['fields']['similar_dishes_globally'], 'Pelau Chicken, Griot')
