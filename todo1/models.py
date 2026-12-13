import secrets

from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone

from . import logic


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    text_box = models.CharField(max_length=200, default="")
    text_box_on = models.BooleanField(default=False)

    def __str__(self):
        return self.user.username


class Streak(models.Model):
    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="streaks")
    name = models.CharField(max_length=100)
    start_date = models.DateField(auto_now_add=True)
    count = models.PositiveIntegerField(default=0)
    last_completed = models.DateField(null=True, blank=True)

    # Optional "how did you do?" rating for every completed day.
    rating_enabled = models.BooleanField(default=False)
    rating_min = models.PositiveSmallIntegerField(default=1)
    rating_max = models.PositiveSmallIntegerField(default=5)

    def __str__(self):
        return f"{self.name}"

    def recompute(self, today=None, save=True):
        """
        Rebuild ``count`` and ``last_completed`` from the completed days.

        The calendar is the source of truth, so editing any past day
        (adding or removing it) changes the streak correctly.
        """
        today = today or timezone.localdate()
        rows = list(self.completions.values_list("completed_date", "rating"))
        counted = {day for day, rating in rows if not logic.is_rest(rating)}
        rest = {day for day, rating in rows if logic.is_rest(rating)}
        count, last_completed = logic.streak_run(counted, today, rest)
        changed = (count, last_completed) != (self.count, self.last_completed)
        self.count, self.last_completed = count, last_completed
        if save and changed:
            self.save(update_fields=["count", "last_completed"])
        return self.count

    def completion_dates(self):
        return set(self.completions.values_list("completed_date", flat=True))


class StreakCompletion(models.Model):
    streak = models.ForeignKey(Streak, on_delete=models.CASCADE, related_name="completions")
    completed_date = models.DateField()
    # How the day went, on the streak's own scale. Null = not rated.
    # A rating of 0 means "rest day": the streak keeps going but the day is not counted.
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    # An optional note about the day.
    comment = models.CharField(max_length=500, blank=True, default="")

    @property
    def is_rest(self):
        return logic.is_rest(self.rating)

    def __str__(self):
        return f"{self.streak.name} - {self.completed_date}"


class Todo(models.Model):
    REPEAT_CHOICES = [
        ("none", "Does not repeat"),
        ("daily", "Every day"),
        ("weekly", "Certain weekdays"),
        ("monthly", "Every month"),
    ]

    profile = models.ForeignKey(Profile, on_delete=models.CASCADE, related_name="todos")
    title = models.CharField(max_length=200)
    created_on = models.DateField(default=timezone.localdate)

    # Repeating: the date of the occurrence you are working on right now.
    # Not repeating: an optional due date.
    repeat = models.CharField(max_length=10, choices=REPEAT_CHOICES, default="none")
    repeat_weekdays = models.CharField(max_length=20, blank=True, default="")  # "0,2,4" (Mon=0)
    repeat_month_day = models.PositiveSmallIntegerField(null=True, blank=True)
    occurrence_date = models.DateField(null=True, blank=True)

    # Progress of the current occurrence.
    manual_done = models.BooleanField(default=False)
    external_progress = models.PositiveSmallIntegerField(default=0)  # 0-100

    # Connections: another streak, or an outside site/course that reports progress.
    link_streak = models.ForeignKey(
        Streak, null=True, blank=True, on_delete=models.SET_NULL, related_name="linked_todos"
    )
    link_name = models.CharField(max_length=100, blank=True, default="")
    link_url = models.URLField(blank=True, default="")
    link_token = models.CharField(max_length=64, blank=True, default="", db_index=True)

    def __str__(self):
        return self.title

    # -- small helpers ------------------------------------------------------

    @property
    def weekdays(self):
        return logic.parse_weekdays(self.repeat_weekdays)

    @property
    def is_repeating(self):
        return self.repeat != "none"

    @property
    def key_date(self):
        """The date a completion of the current occurrence is filed under."""
        return self.occurrence_date or self.created_on

    @property
    def link_type(self):
        if self.link_streak_id:
            return "streak"
        if self.link_token:
            return "external"
        return "none"

    @staticmethod
    def new_token():
        return secrets.token_urlsafe(18)

    def first_occurrence(self, today):
        return logic.next_occurrence(self.repeat, self.weekdays, self.repeat_month_day, today)

    # -- recurrence ---------------------------------------------------------

    def rollover(self, today):
        """
        Start the next occurrence of a repeating todo once the old one has
        passed: parts are un-ticked and progress goes back to zero.
        Returns True if anything changed.
        """
        if not self.is_repeating:
            return False

        if self.occurrence_date is None:
            self.occurrence_date = self.first_occurrence(today)
            self.save(update_fields=["occurrence_date"])
            return True

        if self.occurrence_date >= today:
            return False

        self.occurrence_date = self.first_occurrence(today)
        self.manual_done = False
        self.external_progress = 0
        self.parts.update(done=False)
        self.save(update_fields=["occurrence_date", "manual_done", "external_progress"])
        return True

    # -- progress -----------------------------------------------------------

    def streak_satisfied(self, streak_dates):
        """For streak-linked todos: has the linked streak been done for this occurrence?"""
        dates = streak_dates.get(self.link_streak_id, set())
        if self.is_repeating:
            return self.occurrence_date in dates
        return any(d >= self.created_on for d in dates)

    def evaluate(self, streak_dates=None):
        """Returns ``(complete, percent)`` for the current occurrence."""
        parts = list(self.parts.all())
        parts_done = sum(1 for part in parts if part.done)
        streak_done = None
        if self.link_streak_id:
            streak_done = self.streak_satisfied(streak_dates or {})
        return logic.evaluate_progress(
            self.manual_done, len(parts), parts_done, self.external_progress, streak_done
        )

    def set_complete(self, target):
        """Tick or un-tick the whole todo (and all of its parts)."""
        self.manual_done = bool(target)
        self.parts.update(done=bool(target))
        if not target and self.external_progress >= 100:
            self.external_progress = 0
        self.save(update_fields=["manual_done", "external_progress"])

    def set_external_progress(self, percent):
        self.external_progress = percent
        self.save(update_fields=["external_progress"])

    # -- history (feeds the graphs) ------------------------------------------

    def sync_history(self, today, complete, streak_dates=None):
        """
        Keep TodoCompletion rows in step with reality.

        Streak-linked todos are rebuilt from the streak's calendar, so editing
        an old streak day also fixes the todo history. Other todos just keep a
        row for the current occurrence.
        """
        existing = {row.occurrence_date: row for row in self.completions.all()}

        if self.link_streak_id:
            dates = (streak_dates or {}).get(self.link_streak_id, set())
            wanted = {}
            if self.is_repeating:
                for day in logic.scheduled_dates(
                    self.repeat, self.weekdays, self.repeat_month_day, self.created_on, today
                ):
                    if day in dates:
                        wanted[day] = day
            else:
                first = min((d for d in dates if d >= self.created_on), default=None)
                if first is not None:
                    wanted[self.key_date] = first

            for day, row in existing.items():
                if day not in wanted:
                    row.delete()
            for day, done_on in wanted.items():
                if day not in existing:
                    TodoCompletion.objects.create(todo=self, occurrence_date=day, done_on=done_on)
            return

        key = self.key_date
        if complete and key not in existing:
            TodoCompletion.objects.create(todo=self, occurrence_date=key, done_on=today)
        elif not complete and key in existing:
            existing[key].delete()


class TodoPart(models.Model):
    """One step of a todo. Ticking steps fills the todo's progress bar."""

    todo = models.ForeignKey(Todo, on_delete=models.CASCADE, related_name="parts")
    title = models.CharField(max_length=200)
    done = models.BooleanField(default=False)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return self.title


class TodoCompletion(models.Model):
    """A finished occurrence of a todo. One row per todo per occurrence date."""

    todo = models.ForeignKey(Todo, on_delete=models.CASCADE, related_name="completions")
    occurrence_date = models.DateField()
    done_on = models.DateField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["todo", "occurrence_date"], name="unique_todo_occurrence"),
        ]

    def __str__(self):
        return f"{self.todo.title} - {self.occurrence_date}"
