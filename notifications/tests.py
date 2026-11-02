from datetime import datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.utils import timezone

from bookings.models import Booking
from bookings.services import create_booking
from venues.models import Ground, Sport, Venue

from .tasks import send_due_reminders


class ReminderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.owner = User.objects.create_user("owner", "o@x.com", "pass12345", role="owner")
        cls.cust = User.objects.create_user("cust", "c@x.com", "pass12345", email_verified=True)
        sport = Sport.objects.create(name="Badminton", category="indoor")
        venue = Venue.objects.create(
            owner=cls.owner, name="Hub", address="Main road", city="Hetauda"
        )
        cls.ground = Ground.objects.create(
            venue=venue, sport=sport, name="Court 1", price_per_hour=Decimal("800.00"),
            opening_time=time(6), closing_time=time(21),
        )
        cls.day = timezone.localdate() + timedelta(days=1)
        cls.now = timezone.make_aware(datetime.combine(cls.day, time(6, 0)))  # pretend: 06:00

    def booking(self, start, end, status=Booking.Status.CONFIRMED):
        b = create_booking(self.cust, self.ground.pk, self.day, time(start), time(end))
        Booking.objects.filter(pk=b.pk).update(status=status)
        return b

    def test_reminder_is_sent_once_for_a_booking_in_the_window(self):
        b = self.booking(8, 9)  # starts 2 hours after "now"
        self.assertEqual(send_due_reminders(now=self.now), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["c@x.com"])
        b.refresh_from_db()
        self.assertIsNotNone(b.reminder_sent_at)
        self.assertEqual(send_due_reminders(now=self.now), 0)
        self.assertEqual(len(mail.outbox), 1)

    def test_booking_outside_the_window_is_not_reminded(self):
        self.booking(12, 13)  # 6 hours after "now"
        self.assertEqual(send_due_reminders(now=self.now), 0)

    def test_pending_and_cancelled_bookings_are_not_reminded(self):
        self.booking(8, 9, status=Booking.Status.PENDING)
        self.booking(9, 10, status=Booking.Status.CANCELLED)
        self.assertEqual(send_due_reminders(now=self.now), 0)

    def test_failed_send_is_retried_on_the_next_run(self):
        b = self.booking(8, 9)
        with patch("notifications.emails.booking_reminder", side_effect=OSError("smtp down")):
            self.assertEqual(send_due_reminders(now=self.now), 0)
        b.refresh_from_db()
        self.assertIsNone(b.reminder_sent_at)
        self.assertEqual(send_due_reminders(now=self.now), 1)