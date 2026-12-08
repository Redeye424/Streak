"""
Bring accounts that existed before the ratings/todos update up to date.

    python manage.py upgrade_accounts            # do it
    python manage.py upgrade_accounts --dry-run  # only report what would change

Safe to run more than once. It never deletes a streak or a completed day
(except exact duplicate rows for the same day) and never touches passwords.
"""
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from todo1 import logic
from todo1.models import Profile, Streak


class Command(BaseCommand):
    help = "Make accounts created before the ratings/todos update work with the new version."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Show what would change without saving anything.")

    def handle(self, *args, **options):
        dry = options["dry_run"]
        today = timezone.localdate()
        stats = {
            "profiles_created": 0,
            "streaks_checked": 0,
            "duplicates_removed": 0,
            "ratings_scales_fixed": 0,
            "ratings_clamped": 0,
            "streak_counts_fixed": 0,
        }

        with transaction.atomic():
            # 1. Every user needs a profile (the signal only covers users made after it existed).
            for user in User.objects.filter(profile__isnull=True):
                stats["profiles_created"] += 1
                self.stdout.write(f"  profile missing for {user.username}: creating")
                if not dry:
                    Profile.objects.get_or_create(user=user)

            # 2. Tidy every streak.
            for streak in Streak.objects.all():
                stats["streaks_checked"] += 1

                # 2a. one completion per day
                rows = list(streak.completions.values_list("id", "completed_date", "rating"))
                doomed = logic.duplicate_completion_ids(rows)
                if doomed:
                    stats["duplicates_removed"] += len(doomed)
                    self.stdout.write(f"  {streak}: removing {len(doomed)} duplicate day(s)")
                    if not dry:
                        streak.completions.filter(id__in=doomed).delete()

                # 2b. a sane rating scale
                if not (0 <= streak.rating_min < streak.rating_max <= 100):
                    stats["ratings_scales_fixed"] += 1
                    self.stdout.write(f"  {streak}: invalid rating scale, resetting to 1-5")
                    streak.rating_min, streak.rating_max = 1, 5
                    if not dry:
                        streak.save(update_fields=["rating_min", "rating_max"])

                # 2c. ratings must sit inside the scale
                for completion in streak.completions.exclude(rating__isnull=True):
                    clamped = logic.clamp_rating(completion.rating, streak.rating_min, streak.rating_max)
                    if clamped != completion.rating:
                        stats["ratings_clamped"] += 1
                        if not dry:
                            completion.rating = clamped
                            completion.save(update_fields=["rating"])

                # 2d. rebuild count / last_completed from the calendar
                old = (streak.count, streak.last_completed)
                streak.recompute(today, save=not dry)
                if old != (streak.count, streak.last_completed):
                    stats["streak_counts_fixed"] += 1
                    self.stdout.write(f"  {streak}: streak {old[0]} -> {streak.count}")

            if dry:
                transaction.set_rollback(True)

        label = "Would change" if dry else "Done"
        self.stdout.write(self.style.SUCCESS(label + ":"))
        for key, value in stats.items():
            self.stdout.write(f"  {key.replace('_', ' ')}: {value}")
