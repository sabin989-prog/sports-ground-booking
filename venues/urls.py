from django.urls import path
from . import views

app_name = "venues"

urlpatterns = [
    path("", views.venue_list, name="list"),
    path("<int:pk>/", views.venue_detail, name="detail"),
    path("manage/", views.my_venues, name="my_venues"),
    path("manage/venues/new/", views.venue_create, name="venue_create"),
    path("manage/venues/<int:pk>/edit/", views.venue_edit, name="venue_edit"),
    path("manage/venues/<int:venue_pk>/grounds/new/", views.ground_create, name="ground_create"),
    path("manage/grounds/<int:pk>/edit/", views.ground_edit, name="ground_edit"),
]