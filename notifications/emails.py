from django.conf import settings
from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.urls import reverse


def _link(path):
    return settings.SITE_URL.rstrip("/") + path


def _send(to, subject, template, **context):
    if not to:
        return
    body = render_to_string(f"notifications/email/{template}.txt", context)
    EmailMessage(subject=" ".join(subject.split()), body=body, to=[to]).send()


def verification(user, token):
    link = _link(reverse("accounts:verify_email", args=[token]))
    _send(user.email, "Verify your email address", "verification", user=user, link=link)


def booking_confirmed(booking):
    _send(
        booking.user.email, f"Booking confirmed: {booking.ground.name}", "booking_confirmed",
        booking=booking, my_bookings=_link(reverse("bookings:my_bookings")),
    )


def owner_new_booking(booking):
    owner = booking.ground.venue.owner
    _send(
        owner.email, f"New booking at {booking.ground.venue.name}", "owner_new_booking",
        booking=booking, dashboard=_link(reverse("dashboard:bookings")),
    )


def booking_cancelled(booking, reason):
    _send(
        booking.user.email, f"Booking cancelled: {booking.ground.name}", "booking_cancelled",
        booking=booking, expired=(reason == "expired"), hold=settings.BOOKING_HOLD_MINUTES,
        venues=_link(reverse("venues:list")),
    )


def booking_reminder(booking):
    _send(
        booking.user.email, f"Reminder: your booking at {booking.ground.venue.name}",
        "booking_reminder", booking=booking,
    )


def refund_needed(payment):
    admin_url = _link(reverse("admin:payments_payment_change", args=[payment.pk]))
    _send(
        settings.SUPPORT_EMAIL, f"Refund needed: {payment.purchase_order_id}", "refund_needed",
        payment=payment, admin_url=admin_url,
    )