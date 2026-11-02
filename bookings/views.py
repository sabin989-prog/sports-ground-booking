from datetime import date
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from venues.models import Ground

from .forms import BookingForm
from .models import Booking
from .services import BookingError, cancel_booking, create_booking, get_slots


def _parse_date(value):
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        return None


def ground_book(request, ground_id):
    ground = get_object_or_404(
        Ground.objects.select_related("venue", "sport"),
        pk=ground_id, is_active=True, venue__is_active=True,
    )
    today = timezone.localdate()

    if request.method == "POST":
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if not request.user.email_verified:
            messages.error(
                request,
                "Please verify your email address before booking. "
                "Check your inbox, or ask for a new link on your profile page.",
            )
            return redirect("accounts:profile")
        form = BookingForm(request.POST, ground=ground)
        if form.is_valid():
            try:
                create_booking(
                    request.user, ground.pk,
                    form.cleaned_data["date"], form.cleaned_data["start"],
                    form.cleaned_data["end"],
                )
            except BookingError as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(
                    request, "Booking requested. It is pending until payment is confirmed."
                )
                return redirect("bookings:my_bookings")
        day = form.cleaned_data.get("date") or _parse_date(request.POST.get("date")) or today
    else:
        day = _parse_date(request.GET.get("date")) or today
        form = BookingForm(initial={"date": day}, ground=ground)

    day = max(day, today)
    return render(request, "bookings/ground_book.html", {
        "ground": ground, "form": form, "day": day, "today": today,
        "slots": get_slots(ground, day),
    })

@login_required
def my_bookings(request):
    bookings = Booking.objects.filter(user=request.user).select_related(
        "ground__venue", "ground__sport"
    )
    upcoming = [b for b in bookings if b.is_upcoming]
    history = [b for b in bookings if not b.is_upcoming]
    upcoming.sort(key=lambda b: b.start_datetime)
    return render(request, "bookings/my_bookings.html", {"upcoming": upcoming, "history": history})
    bookings = (
        Booking.objects.filter(user=request.user)
        .select_related("ground__venue", "ground__sport")
        .prefetch_related("payments")
    )


@login_required
@require_POST
def cancel(request, pk):
    booking = get_object_or_404(Booking, pk=pk, user=request.user)
    try:
        cancel_booking(booking)
    except BookingError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "Booking cancelled.")
    return redirect("bookings:my_bookings")