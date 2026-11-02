from datetime import time, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from bookings.models import Booking
from bookings.services import cancel_booking, create_booking
from venues.models import Ground, Sport, Venue

from .models import Payment
from .services import PaymentError, expire_unpaid_bookings, initiate_payment, verify_payment
from .tasks import settle_and_expire
from django.core import mail


def initiate_reply(pidx="PIDX1"):
    return 200, {
        "pidx": pidx,
        "payment_url": f"https://test-pay.khalti.com/?pidx={pidx}",
        "expires_in": 1800,
    }


def lookup_reply(status, pidx="PIDX1", total=160000):
    code = 200 if status in ("Completed", "Pending", "Initiated") else 400
    return code, {
        "pidx": pidx, "total_amount": total, "status": status,
        "transaction_id": "TXN1" if status == "Completed" else None,
        "fee": 0, "refunded": False,
    }


@override_settings(KHALTI_SECRET_KEY="test-key")
class PaymentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.owner = User.objects.create_user("owner", "o@x.com", "pass12345", role="owner")
        cls.cust = User.objects.create_user("cust", "c@x.com", "pass12345", email_verified=True)
        cls.other = User.objects.create_user("other", "x@x.com", "pass12345", email_verified=True)
        sport = Sport.objects.create(name="Badminton", category="indoor")
        venue = Venue.objects.create(
            owner=cls.owner, name="Hub", address="Main road", city="Hetauda"
        )
        cls.ground = Ground.objects.create(
            venue=venue, sport=sport, name="Court 1", price_per_hour=Decimal("800.00"),
            opening_time=time(6), closing_time=time(21),
        )
        cls.day = timezone.localdate() + timedelta(days=1)

    def setUp(self):
        # 2 hours x Rs 800 = Rs 1600 = 160000 paisa
        self.booking = create_booking(self.cust, self.ground.pk, self.day, time(8), time(10))
        self.request = RequestFactory().get("/")

    def start(self, pidx="PIDX1"):
        with patch("payments.services._post", return_value=initiate_reply(pidx)):
            return initiate_payment(self.booking, self.request)

    def check(self, payment, status, **kwargs):
        reply = lookup_reply(status, pidx=payment.pidx, **kwargs)
        with patch("payments.services._post", return_value=reply):
            return verify_payment(payment)

    def test_initiate_sends_amount_in_paisa_and_saves_pidx(self):
        with patch("payments.services._post", return_value=initiate_reply()) as post:
            payment = initiate_payment(self.booking, self.request)
        path, payload = post.call_args[0]
        self.assertEqual(path, "/epayment/initiate/")
        self.assertEqual(payload["amount"], 160000)
        self.assertEqual(payload["purchase_order_id"], payment.purchase_order_id)
        self.assertEqual(payment.pidx, "PIDX1")
        self.assertEqual(payment.status, Payment.Status.INITIATED)

    def test_live_payment_is_reused(self):
        first = self.start()
        with patch("payments.services._post") as post:
            second = initiate_payment(self.booking, self.request)
        post.assert_not_called()
        self.assertEqual(first.pk, second.pk)

    def test_completed_lookup_confirms_the_booking(self):
        payment = self.check(self.start(), "Completed")
        self.booking.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.COMPLETED)
        self.assertEqual(payment.transaction_id, "TXN1")
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)

    def test_verifying_twice_is_safe(self):
        payment = self.check(self.start(), "Completed")
        with patch("payments.services._post") as post:
            verify_payment(payment)
        post.assert_not_called()
        self.assertEqual(Payment.objects.filter(status=Payment.Status.COMPLETED).count(), 1)

    def test_wrong_amount_is_not_confirmed(self):
        payment = self.check(self.start(), "Completed", total=100)
        self.booking.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REFUND_DUE)
        self.assertEqual(self.booking.status, Booking.Status.PENDING)

    def test_pending_status_holds_the_booking(self):
        payment = self.check(self.start(), "Pending")
        self.booking.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(self.booking.status, Booking.Status.PENDING)

    def test_user_canceled_allows_a_new_attempt(self):
        payment = self.check(self.start(), "User canceled")
        self.assertEqual(payment.status, Payment.Status.CANCELED)
        second = self.start(pidx="PIDX2")
        self.assertNotEqual(payment.pk, second.pk)

    def test_paid_after_booking_was_cancelled_needs_refund(self):
        payment = self.start()
        cancel_booking(self.booking)
        payment = self.check(payment, "Completed")
        self.booking.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.REFUND_DUE)
        self.assertEqual(self.booking.status, Booking.Status.CANCELLED)

    def test_cannot_pay_for_a_cancelled_booking(self):
        cancel_booking(self.booking)
        with self.assertRaises(PaymentError):
            self.start()

    def test_cannot_pay_twice(self):
        self.check(self.start(), "Completed")
        self.booking.refresh_from_db()
        with self.assertRaises(PaymentError):
            initiate_payment(self.booking, self.request)

    def test_pay_view_redirects_to_khalti(self):
        self.client.force_login(self.cust)
        with patch("payments.services._post", return_value=initiate_reply()):
            response = self.client.post(reverse("payments:pay", args=[self.booking.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "https://test-pay.khalti.com/?pidx=PIDX1")

    def test_cannot_start_payment_for_someone_elses_booking(self):
        self.client.force_login(self.other)
        response = self.client.post(reverse("payments:pay", args=[self.booking.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(Payment.objects.count(), 0)

    def test_return_view_confirms_using_lookup(self):
        self.start()
        self.client.force_login(self.cust)
        with patch("payments.services._post", return_value=lookup_reply("Completed")):
            response = self.client.get(
                reverse("payments:khalti_return"), {"pidx": "PIDX1", "status": "Completed"}
            )
        self.assertRedirects(response, reverse("bookings:my_bookings"))
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)

    def test_fake_callback_cannot_confirm_a_booking(self):
        self.start()
        self.client.force_login(self.cust)
        with patch("payments.services._post", return_value=lookup_reply("Pending")):
            self.client.get(
                reverse("payments:khalti_return"), {"pidx": "PIDX1", "status": "Completed"}
            )
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.PENDING)

    def test_return_view_is_private_to_the_booking_owner(self):
        self.start()
        self.client.force_login(self.other)
        response = self.client.get(reverse("payments:khalti_return"), {"pidx": "PIDX1"})
        self.assertEqual(response.status_code, 404)

    def test_return_without_pidx_is_404(self):
        self.client.force_login(self.cust)
        response = self.client.get(reverse("payments:khalti_return"))
        self.assertEqual(response.status_code, 404)
    

    def age_booking(self, minutes=30):
        Booking.objects.filter(pk=self.booking.pk).update(
            created_at=timezone.now() - timedelta(minutes=minutes)
        )

    def test_old_unpaid_booking_is_expired_and_slot_freed(self):
        self.age_booking()
        self.assertEqual(expire_unpaid_bookings(), 1)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CANCELLED)
        create_booking(self.other, self.ground.pk, self.day, time(8), time(10))

    def test_fresh_booking_is_kept(self):
        self.assertEqual(expire_unpaid_bookings(), 0)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.PENDING)

    def test_booking_with_a_live_payment_is_kept(self):
        self.start()
        self.age_booking()
        self.assertEqual(expire_unpaid_bookings(), 0)

    def test_booking_with_a_payment_on_hold_is_kept(self):
        self.check(self.start(), "Pending")
        self.age_booking()
        self.assertEqual(expire_unpaid_bookings(), 0)

    def test_booking_whose_payment_link_expired_is_expired(self):
        payment = self.start()
        Payment.objects.filter(pk=payment.pk).update(
            expires_at=timezone.now() - timedelta(minutes=1)
        )
        self.age_booking()
        self.assertEqual(expire_unpaid_bookings(), 1)

    def test_confirmed_booking_is_never_expired(self):
        self.check(self.start(), "Completed")
        self.age_booking()
        self.assertEqual(expire_unpaid_bookings(), 0)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)

    def test_task_settles_payments_before_expiring(self):
        self.start()
        self.age_booking()
        with patch("payments.services._post", return_value=lookup_reply("Completed")):
            result = settle_and_expire()
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CONFIRMED)
        self.assertEqual(result["expired"], 0)

    def test_unverified_user_cannot_start_a_payment(self):
        User = get_user_model()
        User.objects.filter(pk=self.other.pk).update(email_verified=False)
        self.other.refresh_from_db()

        mine = create_booking(self.other, self.ground.pk, self.day, time(12), time(13))
        self.client.force_login(self.other)

        response = self.client.post(reverse("payments:pay", args=[mine.pk]))

        self.assertRedirects(response, reverse("accounts:profile"))
        self.assertEqual(Payment.objects.count(), 0)

    def test_completed_payment_emails_the_customer_and_the_owner(self):
        mail.outbox.clear()
        self.check(self.start(), "Completed")
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["c@x.com", "o@x.com"])

    @override_settings(SUPPORT_EMAIL="support@example.com")
    def test_refund_needed_alerts_support(self):
        mail.outbox.clear()
        self.check(self.start(), "Completed", total=100)
        self.assertEqual([m.to for m in mail.outbox], [["support@example.com"]])

    def test_expiry_emails_the_customer(self):
        self.age_booking()
        mail.outbox.clear()
        expire_unpaid_bookings()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["c@x.com"])
        self.assertIn("not paid", mail.outbox[0].body)
    
