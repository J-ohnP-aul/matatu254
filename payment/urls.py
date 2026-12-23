from django.urls import path

from payment import views

app_name = "payment"

urlpatterns = [
    path("start/<int:payment_id>/", views.payment_start, name="payment-start"),
    path("status/<int:payment_id>/", views.payment_status, name="payment-status"),
    path("status/<int:payment_id>/json/", views.payment_status_json, name="payment-status-json"),
    path("callback/", views.mpesa_callback, name="mpesa-callback"),
    path("receipt/<int:payment_id>/", views.payment_receipt, name="payment-receipt"),
    path("history/", views.payment_history, name="payment-history"),
]
