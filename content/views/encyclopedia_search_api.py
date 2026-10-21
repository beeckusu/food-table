from django.db.utils import ProgrammingError
from django.http import JsonResponse
from django.views import View
from django.contrib.postgres.search import SearchRank
from django.db.models import F, Q, Case, When, Value, IntegerField
from content.models import Encyclopedia
from content.utils.search import build_prefix_search_query


class EncyclopediaSearchApiView(View):
    """
    API endpoint for searching encyclopedia entries.
    Returns JSON with search results including hierarchy breadcrumbs.
    Supports partial matching for better user experience.
    """

    def get(self, request, *args, **kwargs):
        """
        Search encyclopedia entries and return JSON response.
        Query parameter: q (search query)

        Combines two strategies so neither hides the other's hits:
        1. Full-text search with prefix matching (e.g., "chee:*" matches "cheese")
        2. Accent-insensitive ILIKE on name/description, so partial fragments and
           unaccented queries ("com tam" -> "Cơm Tấm") still match
        """
        query = request.GET.get('q', '').strip()

        if not query:
            return JsonResponse({'results': []})

        # Exact matches on name/cuisine_type are boosted to the top, ahead of
        # SearchRank, since a description that mentions the query several
        # times can otherwise out-rank the entry the user is actually after
        # (e.g. searching "Chinese" surfacing dishes whose blurb just mentions
        # it, before the "Chinese" cuisine entry itself).
        exact_name_match = Case(When(name__unaccent__iexact=query, then=Value(1)), default=Value(0), output_field=IntegerField())
        exact_cuisine_match = Case(When(cuisine_type__unaccent__iexact=query, then=Value(1)), default=Value(0), output_field=IntegerField())

        text_match = Q(name__unaccent__icontains=query) | Q(description__unaccent__icontains=query)

        # Strategy 1: Full-text search with prefix matching.
        search_query = build_prefix_search_query(query)
        matched_ids = []
        if search_query is not None:
            try:
                matched_ids = list(
                    Encyclopedia.objects.filter(search_vector=search_query).values_list('pk', flat=True)
                )
            except ProgrammingError:
                matched_ids = []

        # Strategy 2: Union with accent-insensitive ILIKE matches.
        entries = Encyclopedia.objects.annotate(
            exact_name_match=exact_name_match,
            exact_cuisine_match=exact_cuisine_match
        ).filter(Q(pk__in=matched_ids) | text_match).select_related('parent')

        if matched_ids:
            entries = entries.annotate(
                rank=SearchRank(F('search_vector'), search_query)
            ).order_by('-exact_name_match', '-exact_cuisine_match', '-rank', 'name')
        else:
            entries = entries.order_by('-exact_name_match', '-exact_cuisine_match', 'name')

        # Limit to top 20 results and order by relevance
        entries = entries[:20]

        # Build results with hierarchy
        results = []
        for entry in entries:
            results.append({
                'id': entry.id,
                'name': entry.name,
                'slug': entry.slug,
                'hierarchy': entry.get_hierarchy_breadcrumb(),
                'cuisine_type': entry.cuisine_type or '',
                'dish_category': entry.dish_category or '',
            })

        return JsonResponse({'results': results})
