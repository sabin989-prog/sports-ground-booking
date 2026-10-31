from datetime import time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking
from bookings.services import create_booking
from venues.models import Ground, Sport, Venue


class DashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.owner1 = User.objects.create_user("owner1", "o1@x.com", "pass12345", role="owner")
        cls.owner2 = User.objects.create_user("owner2", "o2@x.com", "pass12345", role="owner")
        cls.alice = User.objects.create_user("alice", "a@x.com", "pass12345", first_name="Alice")
        cls.bob = User.objects.create_user("bob", "b@x.com", "pass12345", first_name="Bob")
        sport = Sport.objects.create(name="Badminton", category="indoor")
        cls.venue1 = Venue.objects.create(
            owner=cls.owner1, name="Hub", address="Main road", city="Hetauda"
        )
        cls.venue2 = Venue.objects.create(
            owner=cls.owner2, name="Arena", address="Ring road", city="Kathmandu"
        )
        hours = dict(sport=sport, opening_time=time(6), closing_time=time(21))
        cls.court1 = Ground.objects.create(
            venue=cls.venue1, name="Court 1", price_per_hour=Decimal("800.00"), **hours
        )
        cls.court2 = Ground.objects.create(
            venue=cls.venue1, name="Court 2", price_per_hour=Decimal("500.00"), **hours
        )
        cls.arena_court = Ground.objects.create(
            venue=cls.venue2, name="Arena Court", price_per_hour=Decimal("900.00"), **hours
        )
        cls.today = timezone.localdate()
        cls.tomorrow = cls.today + timedelta(days=1)

    def book(self, user, ground, day=None, start=8, end=10, status=None):
        booking = create_booking(user, ground.pk, day or self.tomorrow, time(start), time(end))
        if status:
            Booking.objects.filter(pk=booking.pk).update(status=status)
            booking.refresh_from_db()
        return booking

    def window(self):
        return {
            "start": (self.today - timedelta(days=1)).isoformat(),
            "end": (self.today + timedelta(days=3)).isoformat(),
        }

    def test_anonymous_is_sent_to_login(self):
        response = self.client.get(reverse("dashboard:overview"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    def test_customer_gets_403(self):
        self.client.force_login(self.alice)
        for name in ("dashboard:overview", "dashboard:bookings", "dashboard:export"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_bookings_list_shows_only_own_venues(self):
        self.book(self.alice, self.court1)
        self.book(self.bob, self.arena_court)
        self.client.force_login(self.owner1)
        response = self.client.get(reverse("dashboard:bookings"))
        self.assertContains(response, "Alice")
        self.assertNotContains(response, "Bob")

    def test_forged_venue_filter_does_not_leak_data(self):
        self.book(self.alice, self.court1)
        self.book(self.bob, self.arena_court)
        self.client.force_login(self.owner1)
        response = self.client.get(reverse("dashboard:bookings"), {"venue": self.venue2.pk})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Bob")
        self.assertNotContains(response, "Arena")

    def test_summary_counts_and_revenue_use_confirmed_only(self):
        self.book(self.alice, self.court1, status=Booking.Status.CONFIRMED)  # 2h x 800
        self.book(self.alice, self.court1, start=10, end=11)  # pending
        self.book(self.alice, self.court2, start=8, end=9, status=Booking.Status.CANCELLED)
        self.client.force_login(self.owner1)
        summary = self.client.get(reverse("dashboard:overview"), self.window()).context["summary"]
        self.assertEqual(summary["revenue"], Decimal("1600.00"))
        self.assertEqual(summary["confirmed"], 1)
        self.assertEqual(summary["pending"], 1)
        self.assertEqual(summary["cancelled"], 1)

    def test_other_owners_data_is_not_counted(self):
        self.book(self.alice, self.court1, status=Booking.Status.CONFIRMED)
        self.book(self.bob, self.arena_court, status=Booking.Status.CONFIRMED)  # 2h x 900
        self.client.force_login(self.owner2)
        summary = self.client.get(reverse("dashboard:overview"), self.window()).context["summary"]
        self.assertEqual(summary["revenue"], Decimal("1800.00"))
        self.assertEqual(summary["confirmed"], 1)

    def test_bookings_outside_the_date_range_are_not_counted(self):
        far = self.today + timedelta(days=10)
        self.book(self.alice, self.court1, day=far, status=Booking.Status.CONFIRMED)
        self.client.force_login(self.owner1)
        summary = self.client.get(reverse("dashboard:overview"), self.window()).context["summary"]
        self.assertEqual(summary["revenue"], Decimal("0.00"))
        self.assertEqual(summary["confirmed"], 0)

    def test_ground_breakdown_shows_hours_revenue_and_idle_grounds(self):
        self.book(self.alice, self.court1, status=Booking.Status.CONFIRMED)
        self.client.force_login(self.owner1)
        rows = self.client.get(reverse("dashboard:overview"), self.window()).context["rows"]
        by_name = {r["ground"].name: r for r in rows}
        self.assertEqual(by_name["Court 1"]["bookings"], 1)
        self.assertEqual(by_name["Court 1"]["hours"], Decimal("2"))
        self.assertEqual(by_name["Court 1"]["revenue"], Decimal("1600.00"))
        self.assertEqual(by_name["Court 2"]["bookings"], 0)
        self.assertNotIn("Arena Court", by_name)

    def test_upcoming_shows_only_the_next_seven_days(self):
        self.book(self.alice, self.court1, status=Booking.Status.CONFIRMED)
        self.book(self.alice, self.court1, day=self.today + timedelta(days=20),
                  status=Booking.Status.CONFIRMED)
        self.client.force_login(self.owner1)
        upcoming = self.client.get(reverse("dashboard:overview")).context["upcoming"]
        self.assertEqual(len(list(upcoming)), 1)

    def test_invalid_date_range_shows_an_error(self):
        self.client.force_login(self.owner1)
        response = self.client.get(
            reverse("dashboard:overview"), {"start": "2026-12-10", "end": "2026-12-01"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "must be on or after")

    def test_csv_export_contains_only_own_bookings(self):
        self.book(self.alice, self.court1)
        self.book(self.bob, self.arena_court)
        self.client.force_login(self.owner1)
        response = self.client.get(reverse("dashboard:export"))
        self.assertEqual(response["Content-Type"], "text/csv")
        content = response.content.decode()
        self.assertIn("Alice", content)
        self.assertNotIn("Bob", content)

    def test_csv_export_neutralises_spreadsheet_formulas(self):
        evil = get_user_model().objects.create_user(
            "evil", "e@x.com", "pass12345", first_name="=SUM(1)"
        )
        self.book(evil, self.court1)
        self.client.force_login(self.owner1)
        content = self.client.get(reverse("dashboard:export")).content.decode()
        self.assertIn("'=SUM(1)", content)
        self.assertNotIn(",=SUM(1)", content)

    def test_export_requires_an_owner(self):
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("dashboard:export")).status_code, 403)