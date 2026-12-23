from django.urls import path

from payment import views

app_name = "payment"

urlpatterns = [
    path("start/<int:payment_id>/", views.payment_start, name="payment-start"),
    path("status/<int:payment_id>/", views.payment_status, name="payment-status"),
]
