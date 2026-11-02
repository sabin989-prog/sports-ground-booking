from django.contrib import admin
from .models import Booking
from notifications.tasks import dispatch, notify_owner_new_booking, send_booking_confirmed

@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("id", "ground", "date", "start_time", "end_time", "user", "total_price", "status")
    list_filter = ("status", "date", "ground__venue")
    search_fields = ("user__username", "user__email", "ground__name", "ground__venue__name")
    date_hierarchy = "date"
    list_select_related = ("ground__venue", "user")
    actions = ["mark_confirmed", "mark_cancelled"]

    @admin.action(description="Mark selected pending bookings as confirmed")
    def mark_confirmed(self, request, queryset):
        ids = list(queryset.filter(status=Booking.Status.PENDING).values_list("pk", flat=True))
        Booking.objects.filter(pk__in=ids).update(status=Booking.Status.CONFIRMED)
        for pk in ids:
            dispatch(send_booking_confirmed, pk)
            dispatch(notify_owner_new_booking, pk)
        self.message_user(request, f"{len(ids)} booking(s) confirmed.")

    @admin.action(description="Mark selected bookings as cancelled")
    def mark_cancelled(self, request, queryset):
        n = queryset.exclude(status=Booking.Status.CANCELLED).update(status=Booking.Status.CANCELLED)
        self.message_user(request, f"{n} booking(s) cancelled.")