from django import forms
from .models import Ground, Sport, Venue


class VenueFilterForm(forms.Form):
    category = forms.ChoiceField(
        required=False, choices=[("", "Any type")] + Sport.Category.choices
    )
    sport = forms.ModelChoiceField(
        queryset=Sport.objects.all(), required=False, empty_label="Any sport"
    )
    city = forms.ChoiceField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        cities = (
            Venue.objects.filter(is_active=True)
            .order_by("city")
            .values_list("city", flat=True)
            .distinct()
        )
        self.fields["city"].choices = [("", "Any city")] + [(c, c) for c in cities]


class VenueForm(forms.ModelForm):
    class Meta:
        model = Venue
        fields = ("name", "address", "city", "description", "image", "is_active")


class GroundForm(forms.ModelForm):
    class Meta:
        model = Ground
        fields = ("sport", "name", "price_per_hour", "opening_time", "closing_time", "is_active")
        widgets = {
            "opening_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "closing_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def __init__(self, *args, venue, **kwargs):
        super().__init__(*args, **kwargs)
        self.venue = venue

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        clash = Ground.objects.filter(venue=self.venue, name__iexact=name)
        if self.instance.pk:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError("This venue already has a ground with that name.")
        return name