from django.contrib import messages
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from .forms import GroundForm, VenueFilterForm, VenueForm
from .models import Ground, Venue
from .permissions import owner_required


def venue_list(request):
    form = VenueFilterForm(request.GET or None)
    grounds = Ground.objects.filter(is_active=True).select_related("sport")
    venues = Venue.objects.filter(is_active=True)

    if form.is_valid():
        data = form.cleaned_data
        if data["category"]:
            grounds = grounds.filter(sport__category=data["category"])
        if data["sport"]:
            grounds = grounds.filter(sport=data["sport"])
        if data["city"]:
            venues = venues.filter(city=data["city"])

    venues = (
        venues.filter(grounds__in=grounds)
        .distinct()
        .prefetch_related(Prefetch("grounds", queryset=grounds, to_attr="matching_grounds"))
    )
    return render(request, "venues/venue_list.html", {"form": form, "venues": venues})


def venue_detail(request, pk):
    venue = get_object_or_404(
        Venue.objects.prefetch_related(
            Prefetch(
                "grounds",
                queryset=Ground.objects.filter(is_active=True).select_related("sport"),
                to_attr="active_grounds",
            )
        ),
        pk=pk,
        is_active=True,
    )
    return render(request, "venues/venue_detail.html", {"venue": venue})


@owner_required
def my_venues(request):
    venues = Venue.objects.filter(owner=request.user).prefetch_related("grounds__sport")
    return render(request, "venues/my_venues.html", {"venues": venues})


@owner_required
def venue_create(request):
    form = VenueForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        venue = form.save(commit=False)
        venue.owner = request.user
        venue.save()
        messages.success(request, "Venue created. Now add a ground.")
        return redirect("venues:ground_create", venue_pk=venue.pk)
    return render(request, "venues/form.html", {"form": form, "title": "Add venue"})


@owner_required
def venue_edit(request, pk):
    venue = get_object_or_404(Venue, pk=pk, owner=request.user)
    form = VenueForm(request.POST or None, request.FILES or None, instance=venue)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Venue updated.")
        return redirect("venues:my_venues")
    return render(request, "venues/form.html", {"form": form, "title": "Edit venue"})


@owner_required
def ground_create(request, venue_pk):
    venue = get_object_or_404(Venue, pk=venue_pk, owner=request.user)
    form = GroundForm(request.POST or None, venue=venue)
    if request.method == "POST" and form.is_valid():
        ground = form.save(commit=False)
        ground.venue = venue
        ground.save()
        messages.success(request, "Ground added.")
        return redirect("venues:my_venues")
    return render(
        request, "venues/form.html", {"form": form, "title": f"Add ground to {venue.name}"}
    )


@owner_required
def ground_edit(request, pk):
    ground = get_object_or_404(
        Ground.objects.select_related("venue"), pk=pk, venue__owner=request.user
    )
    form = GroundForm(request.POST or None, instance=ground, venue=ground.venue)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Ground updated.")
        return redirect("venues:my_venues")
    return render(request, "venues/form.html", {"form": form, "title": f"Edit {ground.name}"})