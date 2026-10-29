from django.contrib import admin
from .models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("id", "booking", "amount", "status", "pidx", "created_at")
    list_filter = ("status", "provider")
    search_fields = ("pidx", "purchase_order_id", "transaction_id", "booking__user__username")
    list_select_related = ("booking__ground",)
    readonly_fields = (
        "booking", "provider", "purchase_order_id", "amount", "pidx", "payment_url",
        "expires_at", "status", "transaction_id", "raw_response",
        "created_at", "updated_at", "verified_at",
    )
    actions = ["mark_refunded"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Mark 'refund needed' payments as refunded (after refunding in Khalti)")
    def mark_refunded(self, request, queryset):
        n = queryset.filter(status=Payment.Status.REFUND_DUE).update(status=Payment.Status.REFUNDED)
        self.message_user(request, f"{n} payment(s) marked as refunded.")