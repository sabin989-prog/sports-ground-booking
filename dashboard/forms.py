from django import forms

from bookings.models import Booking
from venues.models import Venue


def date_field():
    return forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )


class OwnerFilterForm(forms.Form):
    venue = forms.ModelChoiceField(
        queryset=Venue.objects.none(), required=False, empty_label="All my venues"
    )
    start = date_field()
    end = date_field()

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        # Only this owner's venues can ever be chosen
        self.fields["venue"].queryset = Venue.objects.filter(owner=owner)

    def clean(self):
        data = super().clean()
        start, end = data.get("start"), data.get("end")
        if start and end and end < start:
            raise forms.ValidationError("The end date must be on or after the start date.")
        if start and end and (end - start).days > 366:
            raise forms.ValidationError("Please choose a range of at most one year.")
        return data


class OverviewFilterForm(OwnerFilterForm):
    """Same filters, but the dates default to the current month."""

    def __init__(self, *args, defaults, **kwargs):
        super().__init__(*args, **kwargs)
        self.defaults = defaults
        self.initial.setdefault("start", defaults[0])
        self.initial.setdefault("end", defaults[1])

    def clean(self):
        data = super().clean()
        data["start"] = data.get("start") or self.defaults[0]
        data["end"] = data.get("end") or self.defaults[1]
        if data["end"] < data["start"]:
            raise forms.ValidationError("The end date must be on or after the start date.")
        return data


class BookingFilterForm(OwnerFilterForm):
    status = forms.ChoiceField(required=False, choices=[("", "Any status")] + Booking.Status.choices)
    q = forms.CharField(
        required=False, max_length=60, label="Customer",
        widget=forms.TextInput(attrs={"placeholder": "name, phone or email"}),
    )