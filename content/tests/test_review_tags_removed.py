from datetime import date, time

from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse

from content.models import Restaurant, Review, ReviewTag


class ReviewTagsRemovedTest(TestCase):
    """Tags are no longer shown or filterable on the review pages (FT-208)."""

    def setUp(self):
        self.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        self.restaurant = Restaurant.objects.create(name='Noodle House', visited=True)
        self.review = Review.objects.create(
            restaurant=self.restaurant,
            visit_date=date(2025, 1, 15),
            entry_time=time(18, 30),
            party_size=2,
            rating=80,
            created_by=self.staff,
        )
        ReviewTag.objects.create(review=self.review, tag='Spicyzz')
        self.client = Client()
        self.client.login(username='staff', password='pw')

    def test_list_has_no_tag_filter(self):
        response = self.client.get(reverse('content:review_list'))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('tag_options', response.context)
        self.assertNotContains(response, 'name="tags"')
        self.assertNotContains(response, 'Spicyzz')

    def test_list_ignores_stale_tags_param(self):
        response = self.client.get(reverse('content:review_list'), {'tags': 'nonexistent'})
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.review, list(response.context['reviews']))
        labels = [f['label'] for f in response.context['active_filters']]
        self.assertNotIn('Tag', labels)

    def test_detail_has_no_tags(self):
        response = self.client.get(reverse('content:review_detail', kwargs={'pk': self.review.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('tags', response.context)
        self.assertNotContains(response, 'Spicyzz')
