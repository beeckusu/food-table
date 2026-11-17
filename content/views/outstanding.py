from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.db.models import Count, Max, Min
from django.urls import reverse
from django.views.generic import TemplateView

from content.models import MenuItem, RestaurantDish, Review


def draft_reviews():
    return Review.objects.filter(is_draft=True)


def unrated_anticipated_dishes():
    return RestaurantDish.objects.filter(
        status=RestaurantDish.STATUS_WISHLIST, excitement__isnull=True
    )


def unlinked_tried_menu_items():
    """Reviewed dishes with no encyclopedia link, one row per real dish (MenuItem)."""
    return MenuItem.objects.filter(
        encyclopedia_entry__isnull=True, review_dishes__isnull=False
    ).distinct()


def unlinked_anticipated_dishes():
    return RestaurantDish.objects.filter(
        status=RestaurantDish.STATUS_WISHLIST, encyclopedia_entry__isnull=True
    )


class OutstandingWorkView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    """
    Staff-only overview of data that still needs attention: draft reviews,
    anticipated dishes with no excitement score, and dishes not yet linked to
    the encyclopedia. Each section is capped and links to the full filtered list.
    """
    template_name = 'outstanding/list.html'
    SECTION_LIMIT = 25

    def test_func(self):
        return self.request.user.is_staff

    def _unlinked_tried_rows(self):
        items = (
            unlinked_tried_menu_items()
            .select_related('restaurant')
            .annotate(
                # Any of the item's ReviewDishes works for the link API: the
                # link is stored on the shared MenuItem.
                link_dish_id=Min('review_dishes__id'),
                review_count=Count('review_dishes__review', distinct=True),
                latest_review_id=Max('review_dishes__review_id'),
            )
            .order_by('-latest_review_id', 'name')[:self.SECTION_LIMIT]
        )
        # Shape each row like a dish for components/encyclopedia_link_badge.html
        return [
            {
                'id': item.link_dish_id,
                'dish_name': item.name,
                'encyclopedia_entry': None,
                'restaurant': item.restaurant,
                'review_count': item.review_count,
                'latest_review_id': item.latest_review_id,
            }
            for item in items
        ]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        limit = self.SECTION_LIMIT
        dishes_url = reverse('content:review_dish_list')
        anticipated_related = ('restaurant', 'food_festival', 'encyclopedia_entry')

        drafts = draft_reviews()
        unrated = unrated_anticipated_dishes()
        unlinked_tried = unlinked_tried_menu_items()
        unlinked_anticipated = unlinked_anticipated_dishes()

        context.update({
            'section_limit': limit,
            'draft_reviews': (
                drafts.select_related('restaurant', 'food_festival')
                .annotate(dish_count=Count('review_dishes'))
                .order_by('-updated_at')[:limit]
            ),
            'draft_count': drafts.count(),
            'drafts_url': reverse('content:review_list'),

            'unrated_dishes': (
                unrated.select_related(*anticipated_related)
                .prefetch_related('references')
                .order_by('-created_at')[:limit]
            ),
            'unrated_count': unrated.count(),
            'unrated_url': f"{dishes_url}?dish_kind=anticipated&excitement_status=unrated",

            'unlinked_tried': self._unlinked_tried_rows(),
            'unlinked_tried_count': unlinked_tried.count(),
            'unlinked_tried_url': f"{dishes_url}?link_status=unlinked",

            'unlinked_anticipated': (
                unlinked_anticipated.select_related(*anticipated_related)
                .prefetch_related('references')
                .order_by('-created_at')[:limit]
            ),
            'unlinked_anticipated_count': unlinked_anticipated.count(),
            'unlinked_anticipated_url': f"{dishes_url}?dish_kind=anticipated&link_status=unlinked",
        })
        context['unlinked_count'] = (
            context['unlinked_tried_count'] + context['unlinked_anticipated_count']
        )
        context['total_count'] = (
            context['draft_count'] + context['unrated_count'] + context['unlinked_count']
        )
        return context
