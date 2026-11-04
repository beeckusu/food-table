from django.contrib import admin
from content.models import VisitPlan, VisitPlanStop


class VisitPlanStopInline(admin.TabularInline):
    model = VisitPlanStop
    extra = 0
    fields = ['position', 'restaurant', 'notes']
    autocomplete_fields = ['restaurant']


@admin.register(VisitPlan)
class VisitPlanAdmin(admin.ModelAdmin):
    list_display = ['name', 'planned_date', 'created_by', 'created_at']
    search_fields = ['name']
    readonly_fields = ['created_at', 'updated_at']
    inlines = [VisitPlanStopInline]
