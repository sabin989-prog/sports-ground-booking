from django.contrib import admin
from .models import Booking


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
        n = queryset.filter(status=Booking.Status.PENDING).update(status=Booking.Status.CONFIRMED)
        self.message_user(request, f"{n} booking(s) confirmed.")

    @admin.action(description="Mark selected bookings as cancelled")
    def mark_cancelled(self, request, queryset):
        n = queryset.exclude(status=Booking.Status.CANCELLED).update(status=Booking.Status.CANCELLED)
        self.message_user(request, f"{n} booking(s) cancelled.")