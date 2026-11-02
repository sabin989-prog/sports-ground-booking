from django.test import TestCase
from datetime import date, time, timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from venues.models import Ground, Sport, Venue
from .models import Booking
from .services import BookingError, create_booking, get_slots, cancel_booking
from django.core import mail
from django.db import IntegrityError, transaction


class BookingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.owner = User.objects.create_user("owner", "o@x.com", "pass12345", role="owner")
        cls.cust = User.objects.create_user("cust", "c@x.com", "pass12345")
        cls.other = User.objects.create_user("other", "x@x.com", "pass12345")
        sport = Sport.objects.create(name="Badminton", category="indoor")
        venue = Venue.objects.create(owner=cls.owner, name="Hub", address="Main road", city="Hetauda")
        cls.ground = Ground.objects.create(
            venue=venue, sport=sport, name="Court 1", price_per_hour=Decimal("800.00"),
            opening_time=time(6), closing_time=time(21),
        )
        cls.day = timezone.localdate() + timedelta(days=1)

    def book(self, start, end, user=None):
        return create_booking(user or self.cust, self.ground.pk, self.day, time(start), time(end))

    def test_creates_pending_booking_with_server_price(self):
        b = self.book(8, 10)
        self.assertEqual(b.status, Booking.Status.PENDING)
        self.assertEqual(b.total_price, Decimal("1600.00"))

    def test_overlapping_booking_is_rejected(self):
        self.book(8, 10)
        with self.assertRaises(BookingError):
            self.book(9, 11, user=self.other)

    def test_back_to_back_bookings_are_allowed(self):
        self.book(8, 9)
        self.book(9, 10, user=self.other)
        self.assertEqual(Booking.objects.count(), 2)

    def test_cancelled_booking_frees_the_slot(self):
        b = self.book(8, 9)
        cancel_booking(b)
        self.book(8, 9, user=self.other)

    def test_past_booking_is_rejected(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        with self.assertRaises(BookingError):
            create_booking(self.cust, self.ground.pk, yesterday, time(8), time(9))

    def test_outside_opening_hours_is_rejected(self):
        with self.assertRaises(BookingError):
            self.book(5, 6)
        with self.assertRaises(BookingError):
            self.book(20, 22)

    def test_more_than_max_hours_is_rejected(self):
        with self.assertRaises(BookingError):
            self.book(6, 11)

    def test_inactive_ground_is_rejected(self):
        Ground.objects.filter(pk=self.ground.pk).update(is_active=False)
        with self.assertRaises(BookingError):
            self.book(8, 9)

    def test_slots_show_booked_and_free(self):
        self.book(8, 9)
        slots = {s["start"]: s["status"] for s in get_slots(self.ground, self.day)}
        self.assertEqual(slots[time(8)], "booked")
        self.assertEqual(slots[time(9)], "free")

    def test_booking_requires_login(self):
        response = self.client.post(
            reverse("bookings:ground", args=[self.ground.pk]),
            {"date": self.day.isoformat(), "start_time": "08:00", "hours": 1},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)
        self.assertEqual(Booking.objects.count(), 0)

    def test_cannot_cancel_someone_elses_booking(self):
        b = self.book(8, 9)
        self.client.force_login(self.other)
        response = self.client.post(reverse("bookings:cancel", args=[b.pk]))
        self.assertEqual(response.status_code, 404)
        b.refresh_from_db()
        self.assertEqual(b.status, Booking.Status.PENDING)

    def test_my_bookings_shows_only_own_bookings(self):
        self.book(8, 9)
        self.client.force_login(self.cust)
        self.assertContains(self.client.get(reverse("bookings:my_bookings")), "Court 1")
        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(reverse("bookings:my_bookings")), "Court 1")

    def test_confirmed_booking_cannot_be_cancelled_online(self):
        b = self.book(8, 9)
        Booking.objects.filter(pk=b.pk).update(status=Booking.Status.CONFIRMED)
        b.refresh_from_db()
        with self.assertRaises(BookingError):
            cancel_booking(b)

    def test_unverified_user_cannot_book_through_the_site(self):
        newbie = get_user_model().objects.create_user("newbie", "n@x.com", "pass12345")
        self.client.force_login(newbie)
        response = self.client.post(
            reverse("bookings:ground", args=[self.ground.pk]),
            {"date": self.day.isoformat(), "start_time": "08:00", "hours": 1},
        )
        self.assertRedirects(response, reverse("accounts:profile"))
        self.assertEqual(Booking.objects.count(), 0)

    def test_verified_user_can_book_through_the_site(self):
        verified = get_user_model().objects.create_user(
            "verified", "v@x.com", "pass12345", email_verified=True
        )
        self.client.force_login(verified)
        response = self.client.post(
            reverse("bookings:ground", args=[self.ground.pk]),
            {"date": self.day.isoformat(), "start_time": "08:00", "hours": 1},
        )
        self.assertRedirects(response, reverse("bookings:my_bookings"))
        self.assertEqual(Booking.objects.count(), 1)

    def test_cancelling_sends_an_email(self):
        b = self.book(8, 9)
        mail.outbox.clear()
        cancel_booking(b)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.cust.email])
        self.assertIn("cancelled", mail.outbox[0].subject.lower())

class ExclusionConstraintTests(TestCase):
    def setUp(self):
        User = get_user_model()
        owner = User.objects.create_user("own", "own@x.com", "Pass-12345-x")
        self.user = User.objects.create_user("cus", "cus@x.com", "Pass-12345-x")
        sport = Sport.objects.create(name="Futsal", category="outdoor")
        venue = Venue.objects.create(owner=owner, name="V", address="A", city="C")
        self.ground = Ground.objects.create(
            venue=venue, sport=sport, name="G", price_per_hour=1000,
            opening_time=time(6), closing_time=time(22))
        self.day = date.today() + timedelta(days=3)

    def make(self, start, end, status="pending"):
        return Booking.objects.create(
            user=self.user, ground=self.ground, date=self.day,
            start_time=time(start), end_time=time(end), total_price=1000, status=status)

    def test_overlap_is_rejected(self):
        self.make(8, 10)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make(9, 11)

    def test_back_to_back_is_allowed(self):
        self.make(8, 9)
        self.make(9, 10)

    def test_cancelled_does_not_block(self):
        self.make(8, 9, status="cancelled")
        self.make(8, 9)