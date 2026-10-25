from datetime import datetime, timedelta
from django import forms
from django.utils import timezone
from .services import MAX_HOURS, slot_grid


class BookingForm(forms.Form):
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    start_time = forms.ChoiceField(label="Start time")
    hours = forms.IntegerField(
        label="Number of hours", min_value=1, max_value=MAX_HOURS, initial=1,
        help_text=f"Maximum {MAX_HOURS} hours.",
    )

    def __init__(self, *args, ground, **kwargs):
        super().__init__(*args, **kwargs)
        self.ground = ground
        self.fields["start_time"].choices = [
            (s.strftime("%H:%M"), s.strftime("%H:%M")) for s, _ in slot_grid(ground)
        ]

    def clean_date(self):
        value = self.cleaned_data["date"]
        if value < timezone.localdate():
            raise forms.ValidationError("Choose today or a future date.")
        return value

    def clean(self):
        data = super().clean()
        if not all(k in data for k in ("date", "start_time", "hours")):
            return data
        start = datetime.strptime(data["start_time"], "%H:%M").time()
        end_dt = datetime.combine(data["date"], start) + timedelta(hours=data["hours"])
        if end_dt.date() != data["date"]:
            raise forms.ValidationError("A booking cannot run past midnight.")
        data["start"], data["end"] = start, end_dt.time()
        return data