from django.db import models
from datetime import datetime
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from datetime import datetime, timedelta
from venues.models import Ground
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.db.models import DateTimeField, ExpressionWrapper, F, Func, Q, Value


def _stamp(column):
    return ExpressionWrapper(F("date") + F(column), output_field=DateTimeField())


SLOT_RANGE = Func(
    _stamp("start_time"), _stamp("end_time"), Value("[)"),
    function="TSRANGE", output_field=DateTimeRangeField(),
)

class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        CANCELLED = "cancelled", "Cancelled"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bookings"
    )
    ground = models.ForeignKey(Ground, on_delete=models.PROTECT, related_name="bookings")
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    total_price = models.DecimalField(max_digits=10, decimal_places=2)  # price snapshot
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    reminder_sent_at = models.DateTimeField(null=True, blank=True)
    
    class Meta:
        ordering = ["-date", "-start_time"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_time__gt=models.F("start_time")),
                name="booking_end_after_start",
            ),
            ExclusionConstraint(
                name="booking_no_overlap",
                expressions=[
                    ("ground", RangeOperators.EQUAL),
                    (SLOT_RANGE, RangeOperators.OVERLAPS),
                ],
                condition=~Q(status="cancelled"),
            ),
        ]
        indexes = [models.Index(fields=["ground", "date"], name="booking_ground_date_idx")]

    def __str__(self):
        return f"{self.ground} | {self.date} {self.start_time:%H:%M}-{self.end_time:%H:%M}"

    @property
    def start_datetime(self):
        return timezone.make_aware(datetime.combine(self.date, self.start_time))

    @property
    def is_upcoming(self):
        return self.status != self.Status.CANCELLED and self.start_datetime > timezone.now()

    def clean(self):
        """Used by the admin. The website goes through services.create_booking()."""
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError("End time must be after start time.")
        if (
            self.status != self.Status.CANCELLED
            and self.ground_id and self.date and self.start_time and self.end_time
        ):
            from .services import find_conflicts

            if find_conflicts(
                self.ground, self.date, self.start_time, self.end_time, exclude_pk=self.pk
            ).exists():
                raise ValidationError("This slot overlaps another booking.")
    @property
    def latest_payment(self):
        payments = list(self.payments.all())
        return max(payments, key=lambda p: p.created_at) if payments else None
    @property
    def hold_expires_at(self):
        return self.created_at + timedelta(minutes=settings.BOOKING_HOLD_MINUTES)