"""
Tests for the pure streak/todo logic. These need no database:

    python -m unittest todo1.tests_logic
"""
import unittest
from datetime import date, timedelta

from todo1 import logic

TODAY = date(2026, 12, 2)  # a Wednesday


def days_ago(n):
    return TODAY - timedelta(days=n)


class StreakRunTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(logic.streak_run(set(), TODAY), (0, None))

    def test_today_only(self):
        self.assertEqual(logic.streak_run({TODAY}, TODAY), (1, TODAY))

    def test_run_through_today(self):
        dates = {days_ago(i) for i in range(5)}
        self.assertEqual(logic.streak_run(dates, TODAY), (5, TODAY))

    def test_still_alive_if_last_was_yesterday(self):
        dates = {days_ago(i) for i in range(1, 4)}
        self.assertEqual(logic.streak_run(dates, TODAY), (3, days_ago(1)))

    def test_broken_if_last_was_two_days_ago(self):
        dates = {days_ago(2), days_ago(3)}
        self.assertEqual(logic.streak_run(dates, TODAY), (0, days_ago(2)))

    def test_gap_ends_the_run(self):
        dates = {TODAY, days_ago(1), days_ago(3), days_ago(4), days_ago(5)}
        self.assertEqual(logic.streak_run(dates, TODAY)[0], 2)

    def test_editing_a_past_day_into_a_gap_joins_two_runs(self):
        dates = {TODAY, days_ago(1), days_ago(3), days_ago(4)}
        self.assertEqual(logic.streak_run(dates, TODAY)[0], 2)
        dates.add(days_ago(2))
        self.assertEqual(logic.streak_run(dates, TODAY)[0], 5)

    def test_removing_a_past_day_splits_the_run(self):
        dates = {days_ago(i) for i in range(6)}
        dates.discard(days_ago(3))
        self.assertEqual(logic.streak_run(dates, TODAY)[0], 3)

    def test_future_dates_ignored(self):
        self.assertEqual(logic.streak_run({TODAY + timedelta(days=3)}, TODAY), (0, None))


class RatingTests(unittest.TestCase):
    def test_brightness_range(self):
        self.assertEqual(logic.rating_brightness(1, 1, 5), 0.3)
        self.assertEqual(logic.rating_brightness(5, 1, 5), 1.0)
        self.assertEqual(logic.rating_brightness(3, 1, 5), 0.65)

    def test_brightness_is_monotonic_on_zero_based_scale(self):
        values = [logic.rating_brightness(r, 0, 10) for r in range(11)]
        self.assertEqual(values, sorted(values))
        self.assertEqual(values[0], 0.3)
        self.assertEqual(values[-1], 1.0)

    def test_unrated_is_neutral(self):
        self.assertEqual(logic.rating_brightness(None, 1, 5), 0.65)

    def test_out_of_range_is_clamped(self):
        self.assertEqual(logic.rating_brightness(99, 1, 5), 1.0)
        self.assertEqual(logic.rating_brightness(-4, 1, 5), 0.3)

    def test_clamp_rating(self):
        self.assertEqual(logic.clamp_rating("7", 1, 5), 5)
        self.assertEqual(logic.clamp_rating("0", 1, 5), 0)      # 0 is the rest-day score, not clamped up
        self.assertIsNone(logic.clamp_rating("", 1, 5))
        self.assertIsNone(logic.clamp_rating("abc", 1, 5))
        self.assertIsNone(logic.clamp_rating(None, 1, 5))

    def test_validate_scale(self):
        self.assertEqual(logic.validate_rating_scale("1", "10"), (1, 10, None))
        self.assertIsNotNone(logic.validate_rating_scale("5", "5")[2])
        self.assertIsNotNone(logic.validate_rating_scale("8", "2")[2])
        self.assertIsNotNone(logic.validate_rating_scale("-1", "5")[2])
        self.assertIsNotNone(logic.validate_rating_scale("1", "101")[2])
        self.assertIsNotNone(logic.validate_rating_scale("x", "5")[2])


class RecurrenceTests(unittest.TestCase):
    def test_daily(self):
        self.assertEqual(logic.next_occurrence("daily", [], None, TODAY), TODAY)

    def test_weekly_same_day(self):
        # Today is Wednesday (2)
        self.assertEqual(logic.next_occurrence("weekly", [2, 4], None, TODAY), TODAY)

    def test_weekly_later_this_week(self):
        self.assertEqual(logic.next_occurrence("weekly", [4], None, TODAY), date(2026, 12, 4))

    def test_weekly_wraps_to_next_week(self):
        self.assertEqual(logic.next_occurrence("weekly", [0], None, TODAY), date(2026, 12, 7))

    def test_monthly_later_this_month(self):
        self.assertEqual(logic.next_occurrence("monthly", [], 15, TODAY), date(2026, 12, 15))

    def test_monthly_rolls_to_next_month_and_year(self):
        self.assertEqual(logic.next_occurrence("monthly", [], 1, TODAY), date(2027, 1, 1))

    def test_monthly_clamps_short_months(self):
        self.assertEqual(logic.next_occurrence("monthly", [], 31, date(2027, 2, 1)), date(2027, 2, 28))

    def test_scheduled_dates(self):
        dates = logic.scheduled_dates("weekly", [0, 2], None, date(2026, 11, 30), date(2026, 12, 6))
        self.assertEqual(dates, [date(2026, 11, 30), date(2026, 12, 2)])
        self.assertEqual(logic.scheduled_dates("none", [], None, TODAY, TODAY), [])

    def test_parse_and_format_weekdays(self):
        self.assertEqual(logic.parse_weekdays("4, 0,x,9,0"), [0, 4])
        self.assertEqual(logic.format_weekdays([4, 0, 0]), "0,4")
        self.assertEqual(logic.parse_weekdays(""), [])

    def test_describe(self):
        self.assertEqual(logic.describe_repeat("daily", [], None), "Every day")
        self.assertEqual(logic.describe_repeat("weekly", [0, 1, 2, 3, 4], None), "Weekdays")
        self.assertEqual(logic.describe_repeat("weekly", [0, 2], None), "Mon, Wed")
        self.assertEqual(logic.describe_repeat("monthly", [], 22), "Monthly on the 22nd")
        self.assertEqual(logic.describe_repeat("monthly", [], 11), "Monthly on the 11th")
        self.assertEqual(logic.describe_repeat("monthly", [], 3), "Monthly on the 3rd")


class ProgressTests(unittest.TestCase):
    def test_plain_todo(self):
        self.assertEqual(logic.evaluate_progress(False, 0, 0, 0), (False, 0))
        self.assertEqual(logic.evaluate_progress(True, 0, 0, 0), (True, 100))

    def test_parts(self):
        self.assertEqual(logic.evaluate_progress(False, 4, 1, 0), (False, 25))
        self.assertEqual(logic.evaluate_progress(False, 3, 3, 0), (True, 100))

    def test_external_progress_counts(self):
        self.assertEqual(logic.evaluate_progress(False, 0, 0, 40), (False, 40))
        self.assertEqual(logic.evaluate_progress(False, 0, 0, 100), (True, 100))

    def test_best_of_parts_and_external(self):
        self.assertEqual(logic.evaluate_progress(False, 4, 1, 60), (False, 60))

    def test_streak_link_mirrors_streak(self):
        self.assertEqual(logic.evaluate_progress(True, 0, 0, 90, streak_done=False), (False, 0))
        self.assertEqual(logic.evaluate_progress(False, 0, 0, 0, streak_done=True), (True, 100))

    def test_clamp_percent_and_counts(self):
        self.assertEqual(logic.clamp_percent("55.4"), 55)
        self.assertEqual(logic.clamp_percent(250), 100)
        self.assertEqual(logic.clamp_percent(-3), 0)
        self.assertIsNone(logic.clamp_percent("nope"))
        self.assertIsNone(logic.clamp_percent(float("nan")))
        self.assertEqual(logic.percent_from_counts(12, 30), 40)
        self.assertIsNone(logic.percent_from_counts(1, 0))
        self.assertIsNone(logic.percent_from_counts("a", 3))



class UpgradeHelperTests(unittest.TestCase):
    def test_no_duplicates(self):
        rows = [(1, TODAY, None), (2, days_ago(1), 3)]
        self.assertEqual(logic.duplicate_completion_ids(rows), [])

    def test_keeps_lowest_id(self):
        rows = [(5, TODAY, None), (2, TODAY, None), (9, TODAY, None)]
        self.assertEqual(logic.duplicate_completion_ids(rows), [5, 9])

    def test_prefers_the_rated_row(self):
        rows = [(1, TODAY, None), (2, TODAY, 4), (3, TODAY, 2)]
        self.assertEqual(logic.duplicate_completion_ids(rows), [1, 3])


class RestDayTests(unittest.TestCase):
    def test_rest_day_keeps_the_streak_alive_without_counting(self):
        counted = {days_ago(3), days_ago(2), days_ago(0)}
        self.assertEqual(logic.streak_run(counted, TODAY, {days_ago(1)}), (3, TODAY))
        self.assertEqual(logic.streak_run(counted, TODAY)[0], 1)         # without the rest day it would be broken

    def test_rest_day_today_keeps_yesterdays_streak_going(self):
        counted = {days_ago(2), days_ago(1)}
        self.assertEqual(logic.streak_run(counted, TODAY, {TODAY}), (2, TODAY))

    def test_rest_day_yesterday_is_still_alive_today(self):
        self.assertEqual(logic.streak_run({days_ago(2)}, TODAY, {days_ago(1)}), (1, days_ago(1)))

    def test_only_rest_days_count_zero_but_stay_alive(self):
        self.assertEqual(logic.streak_run(set(), TODAY, {TODAY}), (0, TODAY))

    def test_a_rest_day_does_not_bridge_a_real_gap(self):
        self.assertEqual(logic.streak_run({days_ago(5)}, TODAY, {days_ago(1)})[0], 0)
        self.assertEqual(logic.streak_run({days_ago(5), days_ago(0)}, TODAY, {days_ago(3)})[0], 1)

    def test_old_rest_day_alone_does_not_keep_streak_alive(self):
        self.assertEqual(logic.streak_run({days_ago(6)}, TODAY, {days_ago(4)}), (0, days_ago(4)))

    def test_score_zero_is_always_a_rest_day(self):
        self.assertEqual(logic.clamp_rating("0", 1, 5), 0)
        self.assertEqual(logic.clamp_rating(0, 3, 10), 0)
        self.assertTrue(logic.is_rest(0))
        self.assertFalse(logic.is_rest(None))
        self.assertFalse(logic.is_rest(1))
        self.assertEqual(logic.clamp_rating("9", 1, 5), 5)

    def test_scale_cannot_start_at_zero(self):
        self.assertIsNotNone(logic.validate_rating_scale(0, 5)[2])
        self.assertIsNone(logic.validate_rating_scale(1, 5)[2])


if __name__ == "__main__":
    unittest.main()
