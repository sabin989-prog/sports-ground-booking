import uuid
from django.db import models
from django.db.models import Q
from bookings.models import Booking


def new_purchase_order_id():
    return "SG-" + uuid.uuid4().hex[:16].upper()


class Payment(models.Model):
    class Provider(models.TextChoices):
        KHALTI = "khalti", "Khalti"

    class Status(models.TextChoices):
        INITIATED = "initiated", "Initiated"
        PENDING = "pending", "Pending (on hold)"
        COMPLETED = "completed", "Completed"
        CANCELED = "canceled", "Canceled by user"
        EXPIRED = "expired", "Expired"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"
        REFUND_DUE = "refund_due", "Paid, refund needed"

    booking = models.ForeignKey(Booking, on_delete=models.PROTECT, related_name="payments")
    provider = models.CharField(max_length=20, choices=Provider.choices, default=Provider.KHALTI)
    purchase_order_id = models.CharField(
        max_length=40, unique=True, default=new_purchase_order_id
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)  # Rs, snapshot
    pidx = models.CharField(max_length=64, blank=True)
    payment_url = models.URLField(max_length=500, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.INITIATED)
    transaction_id = models.CharField(max_length=64, blank=True)
    note = models.TextField(blank=True)
    raw_response = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["pidx"], condition=~Q(pidx=""), name="unique_nonblank_pidx"
            ),
            models.UniqueConstraint(
                fields=["booking"],
                condition=Q(status="completed"),
                name="one_completed_payment_per_booking",
            ),
        ]
        indexes = [models.Index(fields=["status", "created_at"], name="payment_status_created_idx")]

    def __str__(self):
        return f"{self.purchase_order_id} | {self.get_status_display()} | Rs {self.amount}"

    @property
    def amount_paisa(self):
        return int(self.amount * 100)