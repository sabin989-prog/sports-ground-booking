from django.urls import path

from . import views

app_name = "bookings"

urlpatterns = [
    path("ground/<int:ground_id>/", views.ground_book, name="ground"),
    path("mine/", views.my_bookings, name="my_bookings"),
    path("<int:pk>/cancel/", views.cancel, name="cancel"),
]