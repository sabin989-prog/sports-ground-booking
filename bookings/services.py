from datetime import date, datetime, timedelta
from django.utils import timezone
from venues.models import Ground
from .models import Booking
from notifications.tasks import dispatch, send_booking_cancelled
from venues.models import Ground
from django.db import IntegrityError, transaction

SLOT = timedelta(hours=1)
MAX_HOURS = 4
MAX_DAYS_AHEAD = 60


class BookingError(Exception):
    """A booking rule was broken. The message is safe to show to the user."""


def _aware(day, t):
    return timezone.make_aware(datetime.combine(day, t))


def slot_grid(ground):
    """Hourly (start, end) pairs from opening to closing time."""
    anchor = date(2000, 1, 1)
    cursor = datetime.combine(anchor, ground.opening_time)
    close = datetime.combine(anchor, ground.closing_time)
    grid = []
    while cursor + SLOT <= close:
        grid.append((cursor.time(), (cursor + SLOT).time()))
        cursor += SLOT
    return grid


def find_conflicts(ground, day, start, end, exclude_pk=None):
    """Active bookings that overlap start-end. Cancelled ones never block."""
    qs = Booking.objects.filter(
        ground=ground, date=day, start_time__lt=end, end_time__gt=start
    ).exclude(status=Booking.Status.CANCELLED)
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return qs


def get_slots(ground, day):
    """Every hourly slot for one day, marked free, booked or past (one query)."""
    now = timezone.now()
    taken = list(
        Booking.objects.filter(ground=ground, date=day)
        .exclude(status=Booking.Status.CANCELLED)
        .values_list("start_time", "end_time")
    )
    slots = []
    for start, end in slot_grid(ground):
        if _aware(day, start) <= now:
            status = "past"
        elif any(b_start < end and b_end > start for b_start, b_end in taken):
            status = "booked"
        else:
            status = "free"
        slots.append({"start": start, "end": end, "status": status})
    return slots


def _create_booking(user, ground_id, day, start, end):
    # Checks that need no database
    if end <= start:
        raise BookingError("End time must be after start time.")
    if _aware(day, start) <= timezone.now():
        raise BookingError("You cannot book a time in the past.")
    if day > timezone.localdate() + timedelta(days=MAX_DAYS_AHEAD):
        raise BookingError(f"You can book up to {MAX_DAYS_AHEAD} days ahead.")
    duration = datetime.combine(day, end) - datetime.combine(day, start)
    if duration % SLOT != timedelta(0):
        raise BookingError("Bookings must be in whole hours.")
    hours = duration // SLOT
    if hours > MAX_HOURS:
        raise BookingError(f"You can book at most {MAX_HOURS} hours at a time.")

    with transaction.atomic():
        try:
            # Lock this ground's row so two people cannot book at the same moment
            ground = (
                Ground.objects.select_related("venue")
                .select_for_update(of=("self",))
                .get(pk=ground_id)
            )
        except Ground.DoesNotExist:
            raise BookingError("This ground does not exist.")

        if not (ground.is_active and ground.venue.is_active):
            raise BookingError("This ground is not available for booking.")
        if start < ground.opening_time or end > ground.closing_time:
            raise BookingError(
                f"This ground is open from {ground.opening_time:%H:%M} "
                f"to {ground.closing_time:%H:%M}."
            )
        offset = datetime.combine(day, start) - datetime.combine(day, ground.opening_time)
        if offset % SLOT != timedelta(0):
            raise BookingError("That start time is not a valid slot.")
        if find_conflicts(ground, day, start, end).exists():
            raise BookingError("Sorry, that time is already booked. Please choose another slot.")

        return Booking.objects.create(
            user=user,
            ground=ground,
            date=day,
            start_time=start,
            end_time=end,
            total_price=ground.price_per_hour * hours,  # calculated on the server
            status=Booking.Status.PENDING,
        )
def create_booking(user, ground_id, day, start, end):
    try:
        return _create_booking(user, ground_id, day, start, end)
    except IntegrityError:
        raise BookingError("Sorry, that time is already booked. Please choose another slot.") 


def cancel_booking(booking):
    with transaction.atomic():
        booking = Booking.objects.select_for_update().get(pk=booking.pk)
        if booking.status == Booking.Status.CANCELLED:
            raise BookingError("This booking is already cancelled.")
        if booking.status == Booking.Status.CONFIRMED:
            raise BookingError(
                "This booking is paid. Please contact support to cancel it and arrange a refund."
            )
        if booking.start_datetime <= timezone.now():
            raise BookingError("A booking that has already started cannot be cancelled.")
        booking.status = Booking.Status.CANCELLED
        booking.save(update_fields=["status"])
    dispatch(send_booking_cancelled, booking.pk, "cancelled")
    return booking