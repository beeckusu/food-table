from django.contrib import admin
from content.forms import OpeningPeriodForm
from content.models import Restaurant, RestaurantDish, RestaurantDishReference, RestaurantOpeningPeriod


class RestaurantDishReferenceInline(admin.TabularInline):
    model = RestaurantDishReference
    extra = 1
    fields = ['source', 'source_detail']


class RestaurantDishInline(admin.TabularInline):
    model = RestaurantDish
    extra = 0
    fields = ['dish_name', 'status', 'notes', 'review']
    autocomplete_fields = ['review']


class RestaurantOpeningPeriodInline(admin.TabularInline):
    model = RestaurantOpeningPeriod
    form = OpeningPeriodForm
    extra = 0
    verbose_name = 'opening period'
    verbose_name_plural = 'opening hours (restaurant local time)'


@admin.register(Restaurant)
class RestaurantAdmin(admin.ModelAdmin):
    list_display = ['name', 'city', 'province', 'country', 'postal_code', 'visited', 'is_pop_up', 'is_chain', 'created_at']
    list_filter = ['visited', 'is_pop_up', 'city', 'country']
    search_fields = ['name', 'street_address', 'city', 'province', 'country', 'postal_code', 'website']
    readonly_fields = ['hours_fetched_at', 'created_at', 'updated_at']
    inlines = [RestaurantOpeningPeriodInline, RestaurantDishInline]

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def save_formset(self, request, form, formset, change):
        super().save_formset(request, form, formset, change)
        # Editing hours by hand protects them from being overwritten by the next import
        if formset.model is RestaurantOpeningPeriod and formset.has_changed():
            Restaurant.objects.filter(pk=form.instance.pk).update(hours_source=Restaurant.HOURS_SOURCE_MANUAL)


@admin.register(RestaurantDish)
class RestaurantDishAdmin(admin.ModelAdmin):
    list_display = ['dish_name', 'restaurant', 'food_festival', 'status', 'created_at']
    list_filter = ['status']
    search_fields = ['dish_name', 'restaurant__name', 'food_festival__name']
    autocomplete_fields = ['restaurant', 'food_festival', 'review']
    inlines = [RestaurantDishReferenceInline]
