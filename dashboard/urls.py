from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("bookings/", views.booking_list, name="bookings"),
    path("bookings/export.csv", views.export_csv, name="export"),
]