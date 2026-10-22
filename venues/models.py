from django.db import models
from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator


class Sport(models.Model):
    class Category(models.TextChoices):
        INDOOR = "indoor", "Indoor"
        OUTDOOR = "outdoor", "Outdoor"

    name = models.CharField(max_length=50, unique=True)
    category = models.CharField(max_length=10, choices=Category.choices)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.get_category_display()})"


class Venue(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="venues",
        limit_choices_to={"role": "owner"},
    )
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=80)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="venues/", blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Ground(models.Model):
    """One bookable unit: Court 1, Turf A, etc."""

    venue = models.ForeignKey(Venue, on_delete=models.CASCADE, related_name="grounds")
    sport = models.ForeignKey(Sport, on_delete=models.PROTECT)
    name = models.CharField(max_length=80)
    price_per_hour = models.DecimalField(
        max_digits=8, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    opening_time = models.TimeField()
    closing_time = models.TimeField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["venue", "name"], name="unique_ground_name_per_venue"
            )
        ]

    def __str__(self):
        return f"{self.venue.name} - {self.name}"

    def clean(self):
        if self.opening_time and self.closing_time and self.closing_time <= self.opening_time:
            raise ValidationError("Closing time must be after opening time.")