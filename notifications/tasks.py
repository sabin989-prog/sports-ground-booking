import logging
from datetime import timedelta

from celery import shared_task
from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from . import emails

logger = logging.getLogger(__name__)

RETRY = {
    "autoretry_for": (OSError,),  # SMTP and network errors
    "retry_backoff": True,
    "retry_backoff_max": 600,
    "retry_jitter": True,
    "max_retries": 5,
}


def dispatch(task, *args):
    """Queue a notification. A problem with email must never break a booking or a payment."""
    try:
        task.delay(*args)
    except Exception:
        logger.exception("Could not queue %s %s", task.name, args)
        if settings.CELERY_TASK_ALWAYS_EAGER:  # in tests, show the problem
            raise


def _booking(booking_id, **filters):
    Booking = apps.get_model("bookings", "Booking")
    return (
        Booking.objects.select_related("user", "ground__venue__owner", "ground__sport")
        .filter(pk=booking_id, **filters)
        .first()
    )


@shared_task(**RETRY)
def send_verification_email(user_id):
    from accounts.tokens import make_token

    user = get_user_model().objects.filter(pk=user_id, email_verified=False).first()
    if user:
        emails.verification(user, make_token(user))


@shared_task(**RETRY)
def send_booking_confirmed(booking_id):
    booking = _booking(booking_id, status="confirmed")
    if booking:
        emails.booking_confirmed(booking)


@shared_task(**RETRY)
def notify_owner_new_booking(booking_id):
    booking = _booking(booking_id, status="confirmed")
    if booking:
        emails.owner_new_booking(booking)


@shared_task(**RETRY)
def send_booking_cancelled(booking_id, reason):
    booking = _booking(booking_id, status="cancelled")
    if booking:
        emails.booking_cancelled(booking, reason)


@shared_task(**RETRY)
def send_refund_needed(payment_id):
    Payment = apps.get_model("payments", "Payment")
    payment = (
        Payment.objects.select_related("booking__user", "booking__ground__venue")
        .filter(pk=payment_id, status="refund_due")
        .first()
    )
    if payment:
        emails.refund_needed(payment)


def send_due_reminders(now=None):
    """Email customers whose confirmed booking starts within the reminder window."""
    now = now or timezone.now()
    window_end = now + timedelta(hours=settings.BOOKING_REMINDER_HOURS)
    today = timezone.localdate(now)
    Booking = apps.get_model("bookings", "Booking")
    candidates = Booking.objects.filter(
        status="confirmed",
        reminder_sent_at__isnull=True,
        date__range=(today, today + timedelta(days=1)),
    ).select_related("user", "ground__venue", "ground__sport")
    sent = 0
    for booking in candidates:
        if not (now < booking.start_datetime <= window_end):
            continue
        # Claim the booking first: only one run can win this update
        claimed = Booking.objects.filter(pk=booking.pk, reminder_sent_at__isnull=True).update(
            reminder_sent_at=now
        )
        if not claimed:
            continue
        try:
            emails.booking_reminder(booking)
        except OSError:
            Booking.objects.filter(pk=booking.pk).update(reminder_sent_at=None)
            logger.warning("Reminder for booking %s failed. Retrying on the next run.", booking.pk)
            continue
        sent += 1
    return sent


@shared_task
def send_booking_reminders():
    return {"reminders_sent": send_due_reminders()}