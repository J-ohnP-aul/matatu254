import json
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from payment import mpesa
from payment.forms import PhoneConfirmForm
from payment.models import Payment
from payment.services import apply_query_result, initiate_payment, reconcile_pending_payment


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


@login_required
def payment_receipt(request, payment_id):
    payment = get_object_or_404(
        Payment,
        pk=payment_id,
        passenger=request.user,
        status__in=(
            Payment.Status.SUCCESS,
            Payment.Status.PAID_PENDING_JOURNEY,
        ),
    )
    return _no_store(render(request, "payment/receipt.html", {"payment": payment}))


@login_required
def payment_history(request):
    payments = Payment.objects.filter(passenger=request.user).select_related(
        "trip", "origin_stage", "destination_stage"
    ).order_by("-created_at")
    return _no_store(render(request, "payment/history.html", {"payments": payments}))


@csrf_exempt
@require_POST
def mpesa_callback(request):
    """Validate Daraja identifiers and reconcile callback terminal outcomes safely."""
    content_length = request.META.get("CONTENT_LENGTH")
    if content_length:
        try:
            if int(content_length) > 65_536:
                return JsonResponse({"ResultCode": 1, "ResultDesc": "Callback too large"}, status=413)
        except (TypeError, ValueError):
            return JsonResponse({"ResultCode": 1, "ResultDesc": "Invalid callback"}, status=400)

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Invalid callback"}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Invalid callback"}, status=400)

    body = payload.get("Body")
    callback = body.get("stkCallback") if isinstance(body, dict) else None
    if not isinstance(callback, dict):
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Invalid callback"}, status=400)

    checkout_id = callback.get("CheckoutRequestID")
    merchant_id = callback.get("MerchantRequestID")
    if not checkout_id:
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Invalid callback"}, status=400)

    payment = Payment.objects.filter(checkout_request_id=checkout_id).first()
    if payment is None:
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Unknown payment"}, status=400)
    if not merchant_id or merchant_id != payment.merchant_request_id:
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Merchant mismatch"}, status=400)

    metadata = callback.get("CallbackMetadata", {})
    items = metadata.get("Item", []) if isinstance(metadata, dict) else []
    supplied = {}
    for item in items:
        if isinstance(item, dict) and "Name" in item:
            supplied[item["Name"]] = item.get("Value")

    callback_amount = supplied.get("Amount")
    if callback_amount is not None:
        try:
            if Decimal(str(callback_amount)) != payment.amount:
                return JsonResponse({"ResultCode": 1, "ResultDesc": "Amount mismatch"}, status=400)
        except Exception:
            return JsonResponse({"ResultCode": 1, "ResultDesc": "Invalid amount"}, status=400)

    callback_phone = supplied.get("PhoneNumber")
    if callback_phone is not None and str(callback_phone) != payment.phone_number:
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Phone mismatch"}, status=400)

    result_code = callback.get("ResultCode")
    if not isinstance(result_code, (str, int)):
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Invalid ResultCode"}, status=400)
    result_code = str(result_code)
    if result_code not in {"0", "1032"} and not result_code.isdigit():
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Invalid ResultCode"}, status=400)

    if result_code == "0":
        reconcile_pending_payment(payment)
    elif result_code == "1032":
        apply_query_result(payment, mpesa.QueryResult(
            outcome="cancelled",
            result_code=result_code,
            result_desc=str(callback.get("ResultDesc") or "Cancelled"),
        ))
    elif result_code:
        apply_query_result(payment, mpesa.QueryResult(
            outcome="failed",
            result_code=result_code,
            result_desc=str(callback.get("ResultDesc") or "Payment failed"),
        ))
    return JsonResponse({"ResultCode": 0, "ResultDesc": "Accepted"})


@login_required
def payment_status_json(request, payment_id):
    payment = get_object_or_404(Payment, pk=payment_id, passenger=request.user)
    if payment.status in (
        Payment.Status.PENDING,
        Payment.Status.TIMED_OUT,
        Payment.Status.PAID_PENDING_JOURNEY,
    ):
        reconcile_pending_payment(payment)
        payment.refresh_from_db()

    journey_id = payment.journey_id
    if payment.status == Payment.Status.SUCCESS and journey_id is None:
        from journeys.services import get_active_journey
        active_journey = get_active_journey(payment.passenger)
        if active_journey and active_journey.trip_id == payment.trip_id:
            journey_id = active_journey.pk

    response = JsonResponse({
        "status": payment.status,
        "result_desc": payment.result_desc,
        "journey_id": journey_id,
        "amount": str(payment.amount),
        "mpesa_receipt_number": payment.mpesa_receipt_number,
    })
    return _no_store(response)
