from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from payment.forms import PhoneConfirmForm
from payment.models import Payment
from payment.services import initiate_payment


def _no_store(response):
    response["Cache-Control"] = "no-store"
    return response


@login_required
def payment_start(request, payment_id):
    """Show the server-computed fare and collect/confirm the M-Pesa phone."""
    payment = get_object_or_404(
        Payment,
        pk=payment_id,
        passenger=request.user,
        status=Payment.Status.DRAFT,
    )
    initial_phone = request.user.phone_number or payment.phone_number
    form = PhoneConfirmForm(
        request.POST if request.method == "POST" else None,
        initial={"phone_number": initial_phone},
    )
    if request.method == "POST" and form.is_valid():
        payment.phone_number = form.cleaned_data["phone_number"]
        payment.save(update_fields=["phone_number", "updated_at"])
        initiate_payment(payment)
        return _no_store(redirect("payment:payment-status", payment_id=payment.pk))
    return _no_store(render(request, "payment/confirm.html", {
        "payment": payment,
        "form": form,
    }))


@login_required
def payment_status(request, payment_id):
    payment = get_object_or_404(Payment, pk=payment_id, passenger=request.user)
    return _no_store(render(request, "payment/status.html", {"payment": payment}))
