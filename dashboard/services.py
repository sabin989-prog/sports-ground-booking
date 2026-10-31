from datetime import datetime, timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum

from bookings.models import Booking
from venues.models import Ground

ZERO = Decimal("0.00")
UPCOMING_DAYS = 7


def month_bounds(day):
    first = day.replace(day=1)
    next_first = (first + timedelta(days=32)).replace(day=1)
    return first, next_first - timedelta(days=1)


def owner_bookings(owner):
    """Every booking on a ground that belongs to one of this owner's venues."""
    return Booking.objects.filter(ground__venue__owner=owner)


def summary(owner, start, end, venue=None):
    qs = owner_bookings(owner).filter(date__range=(start, end))
    if venue:
        qs = qs.filter(ground__venue=venue)
    result = qs.aggregate(
        revenue=Sum("total_price", filter=Q(status=Booking.Status.CONFIRMED)),
        confirmed=Count("pk", filter=Q(status=Booking.Status.CONFIRMED)),
        pending=Count("pk", filter=Q(status=Booking.Status.PENDING)),
        cancelled=Count("pk", filter=Q(status=Booking.Status.CANCELLED)),
    )
    result["revenue"] = result["revenue"] or ZERO
    return result


def ground_breakdown(owner, start, end, venue=None):
    """One row per ground (including idle ones): confirmed bookings, hours and revenue."""
    grounds = (
        Ground.objects.filter(venue__owner=owner)
        .select_related("venue", "sport")
        .order_by("venue__name", "name")
    )
    if venue:
        grounds = grounds.filter(venue=venue)
    rows = {
        g.pk: {"ground": g, "bookings": 0, "hours": Decimal("0"), "revenue": ZERO}
        for g in grounds
    }
    confirmed = owner_bookings(owner).filter(
        status=Booking.Status.CONFIRMED, date__range=(start, end)
    )
    if venue:
        confirmed = confirmed.filter(ground__venue=venue)
    for ground_id, day, begin, finish, price in confirmed.values_list(
        "ground_id", "date", "start_time", "end_time", "total_price"
    ):
        row = rows.get(ground_id)
        if row is None:
            continue
        seconds = (datetime.combine(day, finish) - datetime.combine(day, begin)).total_seconds()
        row["bookings"] += 1
        row["hours"] += Decimal(seconds) / Decimal(3600)
        row["revenue"] += price
    return list(rows.values())


def totals(rows):
    return {
        "bookings": sum(r["bookings"] for r in rows),
        "hours": sum((r["hours"] for r in rows), Decimal("0")),
        "revenue": sum((r["revenue"] for r in rows), ZERO),
    }


def upcoming(owner, today, venue=None):
    qs = (
        owner_bookings(owner)
        .filter(
            date__range=(today, today + timedelta(days=UPCOMING_DAYS)),
            status__in=[Booking.Status.CONFIRMED, Booking.Status.PENDING],
        )
        .select_related("user", "ground__venue")
        .order_by("date", "start_time")
    )
    if venue:
        qs = qs.filter(ground__venue=venue)
    return qs


def filtered_bookings(owner, f):
    qs = owner_bookings(owner).select_related(
        "user", "ground__venue", "ground__sport"
    ).prefetch_related("payments")
    if f.get("venue"):
        qs = qs.filter(ground__venue=f["venue"])
    if f.get("status"):
        qs = qs.filter(status=f["status"])
    if f.get("start"):
        qs = qs.filter(date__gte=f["start"])
    if f.get("end"):
        qs = qs.filter(date__lte=f["end"])
    if f.get("q"):
        term = f["q"].strip()
        qs = qs.filter(
            Q(user__username__icontains=term)
            | Q(user__first_name__icontains=term)
            | Q(user__last_name__icontains=term)
            | Q(user__phone__icontains=term)
            | Q(user__email__icontains=term)
        )
    return qs.order_by("-date", "-start_time")