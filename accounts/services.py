from django.utils import timezone
from notifications.tasks import dispatch, send_verification_email

RESEND_AFTER_SECONDS = 120


def request_verification(user):
    """Record the time and queue the verification email."""
    user.email_verification_sent_at = timezone.now()
    user.save(update_fields=["email_verification_sent_at"])
    dispatch(send_verification_email, user.pk)


def can_resend(user):
    sent = user.email_verification_sent_at
    return sent is None or (timezone.now() - sent).total_seconds() >= RESEND_AFTER_SECONDS