from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from bookings.models import Booking

from .models import Payment
from .services import PaymentError, initiate_payment, verify_payment

OUTCOMES = {
    Payment.Status.COMPLETED.value: (messages.SUCCESS, "Payment received. Your booking is confirmed."),
    Payment.Status.CANCELED.value: (
        messages.ERROR, "The payment was cancelled. Your booking is still pending, so you can try again."),
    Payment.Status.EXPIRED.value: (messages.ERROR, "The payment link expired. Please try paying again."),
    Payment.Status.FAILED.value: (messages.ERROR, "The payment failed. Please try again."),
    Payment.Status.PENDING.value: (
        messages.INFO, "Your payment is still being processed. Please check again in a few minutes."),
    Payment.Status.INITIATED.value: (
        messages.INFO, "The payment was not completed. You can pay again from this page."),
    Payment.Status.REFUND_DUE.value: (
        messages.ERROR,
        "We received your payment but could not confirm the booking. Please contact support for a refund."),
    Payment.Status.REFUNDED.value: (messages.INFO, "This payment was refunded."),
}


def _verify_and_report(request, payment):
    try:
        payment = verify_payment(payment)
    except PaymentError as exc:
        messages.error(request, str(exc))
    else:
        level, text = OUTCOMES[payment.status]
        messages.add_message(request, level, text)
    return redirect("bookings:my_bookings")


@login_required
@require_POST
def pay(request, booking_id):
    booking = get_object_or_404(Booking, pk=booking_id, user=request.user)
    if not request.user.email_verified:
        messages.error(
            request,
            "Please verify your email address before paying. "
            "Check your inbox, or ask for a new link on your profile page.",
        )
        return redirect("accounts:profile")
    try:
        payment = initiate_payment(booking, request)
    except PaymentError as exc:
        messages.error(request, str(exc))
        return redirect("bookings:my_bookings")
    if not payment.payment_url.startswith("https://"):
        messages.error(request, "Khalti sent an invalid payment link. Please try again.")
        return redirect("bookings:my_bookings")
    return redirect(payment.payment_url)


@login_required
def khalti_return(request):
    pidx = request.GET.get("pidx", "")
    if not pidx:
        raise Http404
    payment = get_object_or_404(Payment, pidx=pidx, booking__user=request.user)
    return _verify_and_report(request, payment)  # the URL's own status is never trusted


@login_required
@require_POST
def check_status(request, payment_id):
    payment = get_object_or_404(Payment, pk=payment_id, booking__user=request.user)
    return _verify_and_report(request, payment)