from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class ReviewDishListLightboxTest(TestCase):
    """FT-210: photos shown in the review detail modal on the dishes page can be enlarged."""

    def setUp(self):
        User.objects.create_user(username='viewer', password='pw')
        self.client.login(username='viewer', password='pw')
        self.response = self.client.get(reverse('content:review_dish_list'))
        self.assertEqual(self.response.status_code, 200)

    def test_page_includes_shared_lightbox(self):
        self.assertContains(self.response, 'id="imageLightboxModal"', count=1)
        self.assertContains(self.response, 'window.openImageLightbox')

    def test_injected_review_content_drops_nested_modals_and_scripts(self):
        self.assertContains(self.response, "querySelectorAll('.modal, script, style')")
