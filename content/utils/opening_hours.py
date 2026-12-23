"""Restaurant opening hours as minutes into the week.

A moment in the week is a single integer: 0 is Monday 00:00 and MINUTES_PER_WEEK - 1 is
Sunday 23:59, in the restaurant's own local time. An opening period is a pair
(opens_at, closes_at) with opens_at in [0, MINUTES_PER_WEEK) and closes_at greater than
opens_at. A period that runs past the end of Sunday keeps going above MINUTES_PER_WEEK
rather than being split in two, so Sunday 22:00 to Monday 02:00 is (9960, 10200).

This module has no Django imports so the conversion logic can be tested on its own.
"""

MINUTES_PER_DAY = 24 * 60
MINUTES_PER_WEEK = 7 * MINUTES_PER_DAY

DAY_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']


def minute_of_week(weekday, hour, minute=0):
    """weekday follows Python's date.weekday(): 0 is Monday."""
    return weekday * MINUTES_PER_DAY + hour * 60 + minute


def split_minute_of_week(value):
    """Inverse of minute_of_week, wrapping values past the end of the week: (weekday, hour, minute)."""
    value %= MINUTES_PER_WEEK
    weekday, rest = divmod(value, MINUTES_PER_DAY)
    hour, minute = divmod(rest, 60)
    return weekday, hour, minute


def period_from_day_and_times(weekday, opens, closes):
    """One period from a weekday and two datetime.time values.

    A closing time at or before the opening time means the period ends the next day, so
    22:00 to 02:00 is overnight and 00:00 to 00:00 is open the full 24 hours.
    """
    opens_at = minute_of_week(weekday, opens.hour, opens.minute)
    closes_at = minute_of_week(weekday, closes.hour, closes.minute)
    if closes_at <= opens_at:
        closes_at += MINUTES_PER_DAY
    return opens_at, closes_at


def _google_point_to_minute(point):
    # Google numbers days from 0 = Sunday; ours start at 0 = Monday. The API leaves out
    # fields whose value is zero, so a missing day, hour or minute means 0.
    weekday = (point.get('day', 0) - 1) % 7
    return minute_of_week(weekday, point.get('hour', 0), point.get('minute', 0))


def periods_from_google(regular_opening_hours):
    """Convert a Places API (New) regularOpeningHours object into (opens_at, closes_at) pairs.

    Returns an empty list when Google has no hours. A period with no close is Google's
    way of saying open 24 hours, every day, and becomes one period lasting the whole week.
    """
    if not regular_opening_hours:
        return []
    periods = []
    for period in regular_opening_hours.get('periods') or []:
        open_point = period.get('open')
        if open_point is None:
            continue
        opens_at = _google_point_to_minute(open_point)
        close_point = period.get('close')
        if close_point is None:
            closes_at = opens_at + MINUTES_PER_WEEK
        else:
            closes_at = _google_point_to_minute(close_point)
            if closes_at <= opens_at:
                closes_at += MINUTES_PER_WEEK
        periods.append((opens_at, closes_at))
    return sorted(periods)


def _format_minute(value):
    _, hour, minute = split_minute_of_week(value)
    return f'{hour:02d}:{minute:02d}'


def weekly_hours(periods):
    """Group (opens_at, closes_at) pairs into seven days for display, Monday first.

    Returns [{'day': 'Monday', 'hours': ['11:30–14:00', '17:00–22:00']}, ...] with an empty
    list for a closed day. A period of a day or less is listed under the day it opens, so
    Friday 22:00 to 02:00 reads "22:00–02:00" on Friday. A period longer than a day is cut at
    each midnight: "from 08:00" on the first day, "Open 24 hours" on each full day and
    "until 22:00" on the last.
    """
    by_day = [[] for _ in DAY_NAMES]

    def add(start, text):
        by_day[(start // MINUTES_PER_DAY) % 7].append((start % MINUTES_PER_DAY, text))

    for opens_at, closes_at in periods:
        if closes_at - opens_at <= MINUTES_PER_DAY:
            if opens_at % MINUTES_PER_DAY == 0 and closes_at - opens_at == MINUTES_PER_DAY:
                add(opens_at, 'Open 24 hours')
            else:
                add(opens_at, f'{_format_minute(opens_at)}–{_format_minute(closes_at)}')
            continue
        start = opens_at
        while start < closes_at:
            day_end = (start // MINUTES_PER_DAY + 1) * MINUTES_PER_DAY
            end = min(closes_at, day_end)
            starts_at_midnight = start % MINUTES_PER_DAY == 0
            if starts_at_midnight and end == day_end:
                add(start, 'Open 24 hours')
            elif starts_at_midnight:
                add(start, f'until {_format_minute(end)}')
            else:
                add(start, f'from {_format_minute(start)}')
            start = end

    return [
        {'day': name, 'hours': [text for _, text in sorted(entries)]}
        for name, entries in zip(DAY_NAMES, by_day)
    ]


def restaurants_open_during(queryset, start, end):
    """Restaurants from queryset open at any moment from `start` up to but not including `end`.

    Both are minutes into the week with 0 <= start < end <= MINUTES_PER_WEEK. Restaurants
    with no stored hours never match, so this cannot tell closed from unknown.
    """
    # A period that runs past the end of Sunday is stored above MINUTES_PER_WEEK, so early
    # Monday also has to be checked one week later. Q is imported here to keep the rest of
    # the module free of Django.
    from django.db.models import Q
    return queryset.filter(
        Q(opening_periods__opens_at__lt=end, opening_periods__closes_at__gt=start)
        | Q(
            opening_periods__opens_at__lt=end + MINUTES_PER_WEEK,
            opening_periods__closes_at__gt=start + MINUTES_PER_WEEK,
        )
    ).distinct()


def restaurants_open_at(queryset, when):
    """Restaurants from queryset with an opening period covering `when`, a naive local datetime.

    `when` is read as wall-clock time where the restaurant is; it is not converted from UTC.
    Restaurants with no stored hours never match, so this cannot tell closed from unknown.
    """
    minute = minute_of_week(when.weekday(), when.hour, when.minute)
    return restaurants_open_during(queryset, minute, minute + 1)
