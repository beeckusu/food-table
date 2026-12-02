import json

from django.contrib.auth.models import User
from django.test import TestCase, Client
from django.urls import reverse

from content.models import Encyclopedia


class EncyclopediaQuickCreateApiViewTest(TestCase):
    def setUp(self):
        self.client = Client()
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.client.login(username='staff', password='pw')
        self.url = reverse('content:api_encyclopedia_quick_create')

    def post(self, body):
        return self.client.post(self.url, json.dumps(body), content_type='application/json')

    def test_creates_placeholder(self):
        response = self.post({'name': 'Miso-Glazed Eggplant'})

        self.assertEqual(response.status_code, 200)
        entry = Encyclopedia.objects.get(name='Miso-Glazed Eggplant')
        self.assertTrue(entry.is_placeholder)
        self.assertEqual(json.loads(response.content)['entry']['id'], entry.id)

    def test_duplicate_name_returns_existing_entry(self):
        """A retry after a partial failure re-posts names that already exist;
        the response must carry the existing entry so the client can link it."""
        existing = Encyclopedia.objects.create(name='Miso-Glazed Eggplant', slug='miso-glazed-eggplant',
                                               is_placeholder=True)

        response = self.post({'name': 'miso-glazed eggplant'})

        self.assertEqual(response.status_code, 400)
        data = json.loads(response.content)
        self.assertIn('already exists', data['error'])
        self.assertEqual(data['existing_entry']['id'], existing.id)
        self.assertEqual(Encyclopedia.objects.filter(name__iexact='miso-glazed eggplant').count(), 1)

    def test_dotless_i_spelling_returns_existing_entry(self):
        """AI prefill suggests 'Imam Bayildi' while the entry is 'Imam Bayıldı';
        the DB treats them as the same name, so the existing entry comes back."""
        existing = Encyclopedia.objects.create(name='Imam Bayıldı', slug='imam-bayildi', is_placeholder=True)

        response = self.post({'name': 'Imam Bayildi'})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(json.loads(response.content)['existing_entry']['id'], existing.id)
