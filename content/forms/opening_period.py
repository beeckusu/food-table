from datetime import time

from django import forms

from content.models import RestaurantOpeningPeriod
from content.utils.opening_hours import DAY_NAMES, period_from_day_and_times, split_minute_of_week


class OpeningPeriodForm(forms.ModelForm):
    """Edits a stored period as a weekday plus opening and closing times.

    A closing time at or before the opening time means the restaurant closes the next day.
    """

    day = forms.TypedChoiceField(choices=list(enumerate(DAY_NAMES)), coerce=int)
    opens = forms.TimeField(widget=forms.TimeInput(attrs={'type': 'time'}))
    closes = forms.TimeField(
        widget=forms.TimeInput(attrs={'type': 'time'}),
        help_text='At or before the opening time means closing after midnight.',
    )

    class Meta:
        model = RestaurantOpeningPeriod
        fields = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            day, open_hour, open_minute = split_minute_of_week(self.instance.opens_at)
            _, close_hour, close_minute = split_minute_of_week(self.instance.closes_at)
            self.initial.update(day=day, opens=time(open_hour, open_minute), closes=time(close_hour, close_minute))

    def clean(self):
        cleaned = super().clean()
        if not self.errors:
            self.instance.opens_at, self.instance.closes_at = period_from_day_and_times(
                cleaned['day'], cleaned['opens'], cleaned['closes'],
            )
        return cleaned
