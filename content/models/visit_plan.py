from django.contrib.auth.models import User
from django.db import models


class VisitPlan(models.Model):
    """An ordered itinerary of restaurants to visit."""

    name = models.CharField(max_length=255)
    planned_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True, default='')
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='visit_plans',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.name

    def can_edit(self, user):
        return user.is_authenticated and (user.is_staff or self.created_by_id == user.pk)


class VisitPlanStop(models.Model):
    plan = models.ForeignKey(VisitPlan, on_delete=models.CASCADE, related_name='stops')
    restaurant = models.ForeignKey(
        'Restaurant', on_delete=models.CASCADE, related_name='visit_plan_stops'
    )
    position = models.PositiveIntegerField()
    notes = models.CharField(max_length=500, blank=True, default='')

    class Meta:
        ordering = ['position']

    def __str__(self):
        return f'{self.plan.name} #{self.position + 1}: {self.restaurant.name}'
