import csv
from django.shortcuts import render
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.utils import timezone

from venues.permissions import owner_required

from . import services
from .forms import BookingFilterForm, OverviewFilterForm


@owner_required
def overview(request):
    today = timezone.localdate()
    defaults = services.month_bounds(today)
    form = OverviewFilterForm(request.GET or None, owner=request.user, defaults=defaults)
    start, end = defaults
    venue = None
    if form.is_valid():
        start, end = form.cleaned_data["start"], form.cleaned_data["end"]
        venue = form.cleaned_data["venue"]
    rows = services.ground_breakdown(request.user, start, end, venue)
    return render(request, "dashboard/overview.html", {
        "form": form, "start": start, "end": end,
        "summary": services.summary(request.user, start, end, venue),
        "rows": rows,
        "totals": services.totals(rows),
        "upcoming": services.upcoming(request.user, today, venue),
    })


@owner_required
def booking_list(request):
    form = BookingFilterForm(request.GET or None, owner=request.user)
    filters = form.cleaned_data if form.is_valid() else {}
    page = Paginator(services.filtered_bookings(request.user, filters), 25).get_page(
        request.GET.get("page")
    )
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "dashboard/bookings.html", {
        "form": form, "page": page, "querystring": params.urlencode(),
    })


def _safe(value):
    """Stop spreadsheets from running a customer's text as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@owner_required
def export_csv(request):
    form = BookingFilterForm(request.GET or None, owner=request.user)
    filters = form.cleaned_data if form.is_valid() else {}
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="bookings.csv"'
    writer = csv.writer(response)
    writer.writerow([
        "Booking", "Date", "From", "To", "Venue", "Ground", "Customer", "Phone",
        "Email", "Price (Rs)", "Status", "Payment",
    ])
    for b in services.filtered_bookings(request.user, filters):
        payment = b.latest_payment
        writer.writerow([
            b.pk, b.date.isoformat(), f"{b.start_time:%H:%M}", f"{b.end_time:%H:%M}",
            _safe(b.ground.venue.name), _safe(b.ground.name),
            _safe(b.user.get_full_name() or b.user.username), b.user.phone,
            _safe(b.user.email), b.total_price, b.get_status_display(),
            payment.get_status_display() if payment else "",
        ])
    return response