from celery import shared_task

from .services import expire_unpaid_bookings, verify_open_payments


@shared_task
def settle_and_expire():
    """Every minute: settle open payments first, then release unpaid bookings."""
    checked, errors = verify_open_payments(max_age_hours=3)
    expired = expire_unpaid_bookings()
    return {"checked": checked, "errors": errors, "expired": expired}