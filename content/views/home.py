from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.generic import TemplateView
from content.models import Review, Encyclopedia, Recipe


class HomeView(LoginRequiredMixin, TemplateView):
    """
    Home page view displaying recent reviews, quick links, and stats.
    """
    template_name = 'home.html'

    def get_context_data(self, **kwargs):
        """
        Add recent reviews and stats to the context.
        """
        context = super().get_context_data(**kwargs)

        reviews = Review.objects.visible_to(self.request.user)

        # Get 10 most recent reviews
        context['recent_reviews'] = reviews.select_related(
            'created_by'
        ).prefetch_related(
            'images',
            'review_dishes',
            'review_dishes__images'
        ).order_by('-visit_date', '-entry_time')[:10]

        # Calculate stats
        context['stats'] = {
            'encyclopedia_count': Encyclopedia.objects.count(),
            'review_count': reviews.count(),
            'recipe_count': Recipe.objects.count(),
        }

        return context
