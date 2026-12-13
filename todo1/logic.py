"""
Pure helper logic for streaks and todos.

Nothing in here imports Django, so it can be unit-tested with plain
``python -m unittest`` and reused from models, views and tests.
"""
import calendar
from datetime import date, timedelta

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


# ---------------------------------------------------------------------------
# Streaks
# ---------------------------------------------------------------------------

REST_SCORE = 0   # a day scored 0 is a "rest day": keeps the streak alive but is not counted


def is_rest(rating):
    return rating == REST_SCORE and rating is not None


def streak_run(completed_dates, today, rest_dates=()):
    """
    Work out the current streak from the set of days that were completed.

    Returns ``(count, last_completed)``.

    The streak is the unbroken run of days ending at the most recent
    completed day. It is still alive if that day is today or yesterday
    (today can still be completed); otherwise the count is 0.


    ``rest_dates`` are days scored 0: they keep the run unbroken (no gap)
    but they are not added to the count.
    """
    counted = {d for d in completed_dates if d <= today}
    rest = {d for d in rest_dates if d <= today} - counted
    dates = counted | rest
    if not dates:
        return 0, None

    last = max(dates)
    if (today - last).days > 1:
        return 0, last

    count = 0
    day = last
    while day in dates:
        if day in counted:
            count += 1
        day -= timedelta(days=1)
    return count, last


def clamp_rating(value, rating_min, rating_max):
    """Parse a rating and clamp it into the streak's scale. None if blank/invalid."""
    if value is None or value == "":
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    if number == REST_SCORE:
        return REST_SCORE                      # 0 always means "rest day", whatever the scale
    return max(rating_min, min(rating_max, number))


def rating_brightness(rating, rating_min, rating_max):
    """
    How bright a completed day should look, from 0.3 (worst rating) to
    1.0 (best rating). A completed day with no rating gets a neutral 0.65.
    """
    if rating is None:
        return 0.65
    if rating == REST_SCORE:
        return 0.3
    span = rating_max - rating_min
    if span <= 0:
        return 1.0
    fraction = (min(max(rating, rating_min), rating_max) - rating_min) / span
    return round(0.3 + 0.7 * fraction, 3)


def validate_rating_scale(raw_min, raw_max):
    """
    Validate a rating scale typed into a form.

    Returns ``(rating_min, rating_max, error)``. ``error`` is None when valid.
    """
    try:
        rating_min = int(raw_min)
        rating_max = int(raw_max)
    except (TypeError, ValueError):
        return 1, 5, "Rating scale must be two whole numbers."

    if rating_min < 1 or rating_max > 100:
        return 1, 5, "Rating scale must stay between 1 and 100 (a score of 0 is reserved for rest days)."
    if rating_max <= rating_min:
        return 1, 5, "The highest rating must be bigger than the lowest rating."
    return rating_min, rating_max, None


# ---------------------------------------------------------------------------
# Todo recurrence
# ---------------------------------------------------------------------------

def parse_weekdays(text):
    """'0,2,4' -> [0, 2, 4]  (Monday = 0). Ignores anything invalid."""
    days = set()
    for part in (text or "").split(","):
        part = part.strip()
        if part.isdigit() and 0 <= int(part) <= 6:
            days.add(int(part))
    return sorted(days)


def format_weekdays(days):
    return ",".join(str(d) for d in sorted(set(days)))


def _month_day(year, month, day):
    """The given day of a month, clamped to the month's length (31 -> 28 in Feb)."""
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def next_occurrence(repeat, weekdays, month_day, on_or_after):
    """
    The first scheduled date that is on or after ``on_or_after``.

    repeat: 'daily', 'weekly' or 'monthly'
    weekdays: list of ints, Monday = 0 (used by 'weekly')
    month_day: 1-31 (used by 'monthly')
    """
    if repeat == "daily":
        return on_or_after

    if repeat == "weekly":
        days = set(weekdays) or {on_or_after.weekday()}
        for offset in range(7):
            candidate = on_or_after + timedelta(days=offset)
            if candidate.weekday() in days:
                return candidate

    if repeat == "monthly":
        wanted = month_day or on_or_after.day
        candidate = _month_day(on_or_after.year, on_or_after.month, wanted)
        if candidate >= on_or_after:
            return candidate
        year = on_or_after.year + (on_or_after.month == 12)
        month = 1 if on_or_after.month == 12 else on_or_after.month + 1
        return _month_day(year, month, wanted)

    return on_or_after


def scheduled_dates(repeat, weekdays, month_day, start, end):
    """Every scheduled date from ``start`` to ``end`` inclusive (capped at 800)."""
    dates = []
    if repeat not in ("daily", "weekly", "monthly"):
        return dates
    current = next_occurrence(repeat, weekdays, month_day, start)
    while current <= end and len(dates) < 800:
        dates.append(current)
        current = next_occurrence(repeat, weekdays, month_day, current + timedelta(days=1))
    return dates


def describe_repeat(repeat, weekdays, month_day):
    """Human label such as 'Every day' or 'Mon, Wed, Fri'."""
    if repeat == "daily":
        return "Every day"
    if repeat == "weekly":
        days = sorted(weekdays)
        if len(days) == 7:
            return "Every day"
        if days == [0, 1, 2, 3, 4]:
            return "Weekdays"
        if days == [5, 6]:
            return "Weekends"
        return ", ".join(WEEKDAY_NAMES[d] for d in days) or "Weekly"
    if repeat == "monthly":
        if not month_day:
            return "Every month"
        suffix = "th" if 10 <= month_day % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(month_day % 10, "th")
        return f"Monthly on the {month_day}{suffix}"
    return ""


# ---------------------------------------------------------------------------
# Todo progress
# ---------------------------------------------------------------------------

def evaluate_progress(manual_done, parts_total, parts_done, external_percent, streak_done=None):
    """
    Return ``(complete, percent)`` for a todo.

    * streak_done is not None  -> the todo is linked to a streak and mirrors it.
    * otherwise percent is the best of: share of parts ticked, progress reported
      by a linked site/course, and 100 if the user ticked the whole todo.
    """
    if streak_done is not None:
        return bool(streak_done), 100 if streak_done else 0

    percent = 0
    if parts_total:
        percent = parts_done * 100 // parts_total
    percent = max(percent, max(0, min(100, external_percent or 0)))
    if manual_done:
        percent = 100
    return percent >= 100, percent


def clamp_percent(value):
    """Turn any user/webhook value into an int 0..100, or None if unusable."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return int(max(0, min(100, round(number))))


def percent_from_counts(completed, total):
    """Webhook helper: 12 of 30 lessons -> 40."""
    try:
        completed = float(completed)
        total = float(total)
    except (TypeError, ValueError):
        return None
    if total <= 0:
        return None
    return clamp_percent(completed * 100 / total)


# ---------------------------------------------------------------------------
# Upgrading old data
# ---------------------------------------------------------------------------

def duplicate_completion_ids(rows):
    """
    rows: iterable of (id, completed_date, rating).
    Returns the ids to delete so each date keeps exactly one row. The row kept
    is the one with a rating (lowest id first), otherwise the lowest id.
    """
    by_date = {}
    for row_id, day, rating in rows:
        by_date.setdefault(day, []).append((row_id, rating))

    doomed = []
    for entries in by_date.values():
        if len(entries) < 2:
            continue
        entries.sort(key=lambda e: (e[1] is None, e[0]))
        doomed.extend(row_id for row_id, _ in entries[1:])
    return sorted(doomed)
