from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from content.models import Encyclopedia, Restaurant, Review


class EncyclopediaEntryModalTest(TestCase):
    """Every page that finds, creates or edits entries uses the one shared modal."""

    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user('staff', password='pw', is_staff=True)
        cls.visitor = User.objects.create_user('visitor', password='pw')
        entry = Encyclopedia.objects.create(name='Pad Thai', slug='pad-thai', description='Noodles')
        restaurant = Restaurant.objects.create(name='R')
        review = Review.objects.create(restaurant=restaurant, visit_date='2026-01-01', entry_time='12:00',
                                       party_size=1, rating=80, created_by=cls.staff)
        cls.public_urls = [
            reverse('content:encyclopedia_detail', args=[entry.slug]),
            reverse('content:restaurant_detail', args=[restaurant.pk]),
            reverse('content:review_detail', args=[review.pk]),
            reverse('content:review_list'),
            reverse('content:review_dish_list'),
        ]
        cls.outstanding_url = reverse('content:outstanding')

    def test_staff_pages_have_exactly_one_modal_and_its_script(self):
        self.client.force_login(self.staff)
        for url in [*self.public_urls, self.outstanding_url]:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, 'id="encyclopediaEntryModal"', count=1)
                self.assertContains(response, 'js/encyclopedia_entry_modal.js', count=1)
                self.assertContains(response, 'js/utils.js', count=1)

    def test_modal_follows_review_modal_so_it_opens_on_top(self):
        self.client.force_login(self.staff)
        html = self.client.get(self.outstanding_url).content.decode()
        self.assertLess(html.index('id="reviewModal"'), html.index('id="encyclopediaEntryModal"'))

    def test_visitors_do_not_get_the_modal(self):
        self.client.force_login(self.visitor)
        for url in self.public_urls:
            with self.subTest(url=url):
                self.assertNotContains(self.client.get(url), 'encyclopediaEntryModal')
