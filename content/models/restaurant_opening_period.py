from django.db import models
from django.db.models import F, Q

from content.utils.opening_hours import DAY_NAMES, MINUTES_PER_WEEK, split_minute_of_week
from .restaurant import Restaurant


class RestaurantOpeningPeriod(models.Model):
    """One span of time a restaurant is open during a normal week, in its local time.

    Both ends are minutes into the week, with 0 being Monday 00:00; see
    content/utils/opening_hours.py. closes_at can exceed one week for a period that
    runs from Sunday night into Monday.
    """

    restaurant = models.ForeignKey(
        Restaurant,
        on_delete=models.CASCADE,
        related_name='opening_periods',
    )
    opens_at = models.PositiveIntegerField()
    closes_at = models.PositiveIntegerField()

    class Meta:
        ordering = ['restaurant', 'opens_at']
        indexes = [
            models.Index(fields=['opens_at', 'closes_at'], name='content_openperiod_span_idx'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(opens_at__lt=MINUTES_PER_WEEK),
                name='content_openperiod_opens_within_week',
            ),
            models.CheckConstraint(
                condition=Q(closes_at__gt=F('opens_at'))
                & Q(closes_at__lte=F('opens_at') + MINUTES_PER_WEEK),
                name='content_openperiod_closes_after_opens',
            ),
        ]

    def __str__(self):
        open_day, open_hour, open_minute = split_minute_of_week(self.opens_at)
        close_day, close_hour, close_minute = split_minute_of_week(self.closes_at)
        closes = f'{close_hour:02d}:{close_minute:02d}'
        if close_day != open_day or self.closes_at - self.opens_at >= 24 * 60:
            closes = f'{DAY_NAMES[close_day]} {closes}'
        return f'{self.restaurant.name}: {DAY_NAMES[open_day]} {open_hour:02d}:{open_minute:02d}–{closes}'
