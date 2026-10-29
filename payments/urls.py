from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("pay/<int:booking_id>/", views.pay, name="pay"),
    path("khalti/return/", views.khalti_return, name="khalti_return"),
    path("<int:payment_id>/check/", views.check_status, name="check"),
]