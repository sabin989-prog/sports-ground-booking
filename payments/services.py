import json
import urllib.error
import urllib.request
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.db.models import Q
from bookings.models import Booking
from .models import Payment
from notifications.tasks import (
    dispatch, notify_owner_new_booking, send_booking_cancelled,
    send_booking_confirmed, send_refund_needed,
)



MIN_AMOUNT_PAISA = 1000  # Khalti minimum: Rs 10
TIMEOUT_SECONDS = 20
FINAL = (Payment.Status.COMPLETED, Payment.Status.REFUND_DUE, Payment.Status.REFUNDED)


class PaymentError(Exception):
    """Something went wrong with a payment. The message is safe to show the user."""


def _post(path, payload):
    """POST JSON to Khalti. Returns (http_status, parsed_json). Does not raise on 4xx."""
    if not settings.KHALTI_SECRET_KEY:
        raise PaymentError("Online payment is not set up yet.")
    request = urllib.request.Request(
        f"{settings.KHALTI_BASE_URL.rstrip('/')}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Key {settings.KHALTI_SECRET_KEY}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "SportsGroundBooking/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            status, body = response.status, response.read()
    except urllib.error.HTTPError as exc:  # Khalti answers 400 and 401 with a JSON body
        status, body = exc.code, exc.read()
    except OSError:  # no network, DNS problem, timeout
        raise PaymentError("Could not reach Khalti. Please try again in a moment.")
    try:
        return status, json.loads(body)
    except ValueError:
        raise PaymentError("Khalti sent an unexpected reply. Please try again later.")


def _fail(payment, note):
    payment.status = Payment.Status.FAILED
    payment.note = note[:1000]
    payment.save(update_fields=["status", "note", "updated_at"])


def initiate_payment(booking, request):
    """Start (or resume) a Khalti payment for a pending booking. Returns the Payment."""
    with transaction.atomic():
        booking = (
            Booking.objects.select_for_update(of=("self",))
            .select_related("ground")
            .get(pk=booking.pk)
        )
        if booking.status == Booking.Status.CONFIRMED:
            raise PaymentError("This booking is already paid.")
        if booking.status != Booking.Status.PENDING:
            raise PaymentError("Only pending bookings can be paid.")
        if not booking.is_upcoming:
            raise PaymentError("This booking has already started, so it cannot be paid.")
        amount_paisa = int(booking.total_price * 100)
        if amount_paisa < MIN_AMOUNT_PAISA:
            raise PaymentError("The minimum online payment is Rs 10.")
        if booking.payments.filter(status=Payment.Status.PENDING).exists():
            raise PaymentError(
                "A payment for this booking is still being processed. "
                "Please use 'Check payment status'."
            )
        live = (
            booking.payments.filter(
                status=Payment.Status.INITIATED, expires_at__gt=timezone.now()
            )
            .exclude(payment_url="")
            .first()
        )
        if live:
            return live  # resume the link that is still valid
        payment = Payment.objects.create(booking=booking, amount=booking.total_price)

    payload = {
        "return_url": request.build_absolute_uri(reverse("payments:khalti_return")),
        "website_url": request.build_absolute_uri("/"),
        "amount": amount_paisa,
        "purchase_order_id": payment.purchase_order_id,
        "purchase_order_name": f"{booking.ground.name} {booking.date:%d %b %Y}"[:100],
    }
    try:
        http_status, data = _post("/epayment/initiate/", payload)
    except PaymentError as exc:
        _fail(payment, str(exc))
        raise
    if http_status != 200 or not data.get("pidx") or not data.get("payment_url"):
        _fail(payment, f"Khalti refused the request ({http_status}): {data}")
        raise PaymentError("Khalti could not start the payment. Please try again.")

    payment.pidx = data["pidx"]
    payment.payment_url = data["payment_url"]
    payment.expires_at = timezone.now() + timedelta(seconds=int(data.get("expires_in", 1800)))
    payment.raw_response = data
    payment.save()
    return payment


def verify_payment(payment):
    """Ask Khalti for the real status and apply it. Safe to call many times."""
    payment = Payment.objects.get(pk=payment.pk)
    if payment.status in FINAL or not payment.pidx:
        return payment
    http_status, data = _post("/epayment/lookup/", {"pidx": payment.pidx})
    if http_status == 401:
        raise PaymentError("The payment service key is invalid. Please contact support.")
    return _apply_lookup(payment.pk, data)


def _apply_lookup(payment_id, data):
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment_id)
        if payment.status in FINAL:
            return payment
        if data.get("pidx") != payment.pidx:
            raise PaymentError(
                "Khalti could not confirm this payment yet. Please try again shortly."
            )

        previous = payment.status
        khalti_status = data.get("status")
        payment.raw_response = data
        payment.verified_at = timezone.now()
        payment.transaction_id = data.get("transaction_id") or payment.transaction_id

        if khalti_status == "Completed":  # the only success status
            _settle_completed(payment, data)
        elif khalti_status == "User canceled":
            payment.status = Payment.Status.CANCELED
        elif khalti_status == "Expired":
            payment.status = Payment.Status.EXPIRED
        elif khalti_status == "Initiated":
            payment.status = Payment.Status.INITIATED
        elif khalti_status == "Refunded":
            payment.status = Payment.Status.REFUNDED
        else:  # Pending, Partially refunded, anything unexpected: hold, do not confirm
            payment.status = Payment.Status.PENDING
            payment.note = f"Khalti status '{khalti_status}'. Held for review."
        payment.save()
    if payment.status != previous:  # only after the transaction has committed
        _notify_payment_change(payment)
    return payment


def _notify_payment_change(payment):
    if payment.status == Payment.Status.COMPLETED:
        dispatch(send_booking_confirmed, payment.booking_id)
        dispatch(notify_owner_new_booking, payment.booking_id)
    elif payment.status == Payment.Status.REFUND_DUE:
        dispatch(send_refund_needed, payment.pk)

def _settle_completed(payment, data):
    """Khalti says the money arrived. Confirm the booking only if everything matches."""
    try:
        paid = int(data.get("total_amount"))
    except (TypeError, ValueError):
        paid = None
    if paid != payment.amount_paisa:
        payment.status = Payment.Status.REFUND_DUE
        payment.note = (
            f"Amount mismatch: expected {payment.amount_paisa} paisa, Khalti reports {paid}."
        )
        return

    booking = Booking.objects.select_for_update().get(pk=payment.booking_id)
    already_paid = booking.payments.filter(status=Payment.Status.COMPLETED).exclude(
        pk=payment.pk
    ).exists()
    if booking.status == Booking.Status.CANCELLED or already_paid:
        payment.status = Payment.Status.REFUND_DUE
        payment.note = "Paid, but the booking was cancelled or already paid. Refund needed."
        return

    if booking.status != Booking.Status.CONFIRMED:
        booking.status = Booking.Status.CONFIRMED
        booking.save(update_fields=["status"])
    payment.status = Payment.Status.COMPLETED


def verify_open_payments(max_age_hours=48):
    """Check every unfinished payment with Khalti. Returns (checked, errors)."""
    since = timezone.now() - timedelta(hours=max_age_hours)
    open_payments = Payment.objects.filter(
        status__in=[Payment.Status.INITIATED, Payment.Status.PENDING], created_at__gte=since
    ).exclude(pidx="")
    checked = errors = 0
    for payment in open_payments:
        checked += 1
        try:
            verify_payment(payment)
        except PaymentError:
            errors += 1
    return checked, errors

def expire_unpaid_bookings(now=None):
    """Cancel pending bookings that were never paid. Returns how many were cancelled."""
    now = now or timezone.now()
    cutoff = now - timedelta(minutes=settings.BOOKING_HOLD_MINUTES)
    stale_ids = list(
        Booking.objects.filter(status=Booking.Status.PENDING, created_at__lt=cutoff)
        .values_list("pk", flat=True)
    )
    expired = 0
    for pk in stale_ids:
        cancelled = False
        with transaction.atomic():
            booking = Booking.objects.select_for_update().get(pk=pk)
            if booking.status != Booking.Status.PENDING:
                continue
            in_progress = booking.payments.filter(
                Q(status=Payment.Status.PENDING)
                | Q(status=Payment.Status.INITIATED, expires_at__gt=now)
            ).exists()
            if in_progress:
                continue
            booking.status = Booking.Status.CANCELLED
            booking.save(update_fields=["status"])
            cancelled = True
        if cancelled:
            expired += 1
            dispatch(send_booking_cancelled, pk, "expired")
    return expired