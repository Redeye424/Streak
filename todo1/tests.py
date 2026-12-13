from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta

from .models import Profile, Streak


class StreakRestartTests(TestCase):
	def test_expired_zero_streak_can_be_restarted(self):
		user = User.objects.create_user(username="streak-user", password="test-pass")
		profile = Profile.objects.get(user=user)
		today = timezone.localdate()
		streak = Streak.objects.create(
			profile=profile,
			name="Exercise",
			count=4,
			last_completed=today - timedelta(days=2),
		)
		self.client.force_login(user)

		self.client.get(reverse("home"))
		streak.refresh_from_db()
		self.assertEqual(streak.count, 0)
		self.assertIsNone(streak.last_completed)

		response = self.client.post(
			reverse("home"),
			{"action": "complete_streak", "streak_id": streak.id},
		)

		streak.refresh_from_db()
		self.assertEqual(response.status_code, 302)
		self.assertEqual(streak.count, 1)
		self.assertEqual(streak.last_completed, today)

	def test_user_can_delete_own_streak(self):
		user = User.objects.create_user(username="delete-user", password="test-pass")
		profile = Profile.objects.get(user=user)
		streak = Streak.objects.create(profile=profile, name="Read")
		self.client.force_login(user)

		response = self.client.post(
			reverse("home"),
			{"action": "Delete_Streak_Id", "Delete_Streak_Id": streak.id},
		)

		self.assertEqual(response.status_code, 302)
		self.assertFalse(Streak.objects.filter(id=streak.id).exists())


class StreakLandingTests(TestCase):
	def test_anonymous_user_sees_landing_page(self):
		response = self.client.get(reverse("home"))

		self.assertEqual(response.status_code, 200)
		self.assertContains(response, "Turn small wins into a streak you can be proud of.")
		self.assertContains(response, "Start for free")
		self.assertContains(response, "I already have an account")
		self.assertContains(response, "Welcome to Streak")
