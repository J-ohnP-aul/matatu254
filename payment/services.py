"""Payment state transitions and journey gating."""

from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from payment import mpesa
from payment.models import Payment

ACTIVE_STATUSES = [
    Payment.Status.DRAFT,
    Payment.Status.PENDING,
    Payment.Status.INITIATION_UNKNOWN,
]
BLOCKING_STATUSES = [
    Payment.Status.PENDING,
    Payment.Status.INITIATION_UNKNOWN,
]


class ActivePaymentError(Exception):
    """Raised when the passenger already has a pending/unknown attempt."""


def get_blocking_payment(passenger):
    now = timezone.now()
    return (
        Payment.objects
        .filter(passenger=passenger)
        .filter(
            Q(status=Payment.Status.PENDING)
            | Q(status=Payment.Status.INITIATION_UNKNOWN, expires_at__isnull=True)
            | Q(status=Payment.Status.INITIATION_UNKNOWN, expires_at__gt=now)
        )
        .order_by("-created_at")
        .first()
    )


@transaction.atomic
def create_draft_payment(passenger, trip, destination_stage, fare_rule):
    """Cancel any prior draft, expire stale unknowns, and create a new draft."""
    now = timezone.now()
    Payment.objects.select_for_update().filter(
        passenger=passenger, status=Payment.Status.INITIATION_UNKNOWN,
        expires_at__lte=now,
    ).update(
        status=Payment.Status.TIMED_OUT,
        result_desc="Payment initiation was never verified.",
        completed_at=now,
    )
    Payment.objects.select_for_update().filter(
        passenger=passenger, status=Payment.Status.DRAFT
    ).update(
        status=Payment.Status.CANCELLED,
        result_desc="Replaced by a new destination selection.",
        completed_at=now,
    )
    try:
        return Payment.objects.create(
            passenger=passenger,
            trip=trip,
            origin_stage=fare_rule.origin_stage,
            destination_stage=destination_stage,
            fare_rule=fare_rule,
            amount=fare_rule.amount,
            status=Payment.Status.DRAFT,
            phone_number="",
        )
    except IntegrityError as exc:
        raise ActivePaymentError(
            "A payment attempt is already in progress."
        ) from exc


@transaction.atomic
def initiate_payment(payment):
    """Send STK Push for a confirmed draft and record the supplier outcome."""
    if payment.status != Payment.Status.DRAFT:
        return payment
    now = timezone.now()
    window = timedelta(minutes=getattr(settings, "MPESA_PENDING_WINDOW_MINUTES", 3))
    try:
        checkout_id, merchant_id = mpesa.stk_push(payment)
    except mpesa.MpesaInitiationError as exc:
        payment.status = Payment.Status.FAILED
        payment.result_desc = str(exc)
        payment.completed_at = now
        payment.save(update_fields=["status", "result_desc", "completed_at", "updated_at"])
        return payment
    except mpesa.MpesaInitiationUnknownError as exc:
        payment.status = Payment.Status.INITIATION_UNKNOWN
        payment.result_desc = str(exc)
        payment.expires_at = now + window
        payment.save(update_fields=["status", "result_desc", "expires_at", "updated_at"])
        return payment

    payment.status = Payment.Status.PENDING
    payment.checkout_request_id = checkout_id
    payment.merchant_request_id = merchant_id
    payment.initiated_at = now
    payment.expires_at = now + window
    payment.save(update_fields=[
        "status", "checkout_request_id", "merchant_request_id",
        "initiated_at", "expires_at", "updated_at",
    ])
    return payment


@transaction.atomic
def apply_query_result(payment, result):
    """Apply one supplier result and create at most one journey on success."""
    payment = Payment.objects.select_for_update().select_related(
        "passenger", "trip", "origin_stage", "destination_stage", "fare_rule"
    ).get(pk=payment.pk)

    if result.outcome == "success":
        if payment.status == Payment.Status.SUCCESS or payment.journey_id:
            return payment
        if payment.status not in (
            Payment.Status.PENDING,
            Payment.Status.TIMED_OUT,
            Payment.Status.PAID_PENDING_JOURNEY,
        ):
            return payment
        if result.amount is not None and result.amount != payment.amount:
            payment.result_code = result.result_code
            payment.result_desc = "Supplier amount did not match the server fare."
            payment.save(update_fields=["result_code", "result_desc", "updated_at"])
            return payment
        if result.phone_number is not None and result.phone_number != payment.phone_number:
            payment.result_code = result.result_code
            payment.result_desc = "Supplier phone did not match the confirmed payment phone."
            payment.save(update_fields=["result_code", "result_desc", "updated_at"])
            return payment

        now = timezone.now()
        trip = payment.trip
        if trip.status != trip.Status.ACTIVE:
            updated = Payment.objects.filter(
                pk=payment.pk,
                status__in=(
                    Payment.Status.PENDING,
                    Payment.Status.TIMED_OUT,
                    Payment.Status.PAID_PENDING_JOURNEY,
                ),
            ).update(
                status=Payment.Status.PAID_PENDING_JOURNEY,
                mpesa_receipt_number=result.mpesa_receipt_number or payment.mpesa_receipt_number,
                result_code=result.result_code,
                result_desc=result.result_desc,
                completed_at=now,
                updated_at=now,
            )
            if updated:
                payment.status = Payment.Status.PAID_PENDING_JOURNEY
                payment.completed_at = now
            return payment

        claimed = Payment.objects.filter(
            pk=payment.pk,
            status__in=(
                Payment.Status.PENDING,
                Payment.Status.TIMED_OUT,
                Payment.Status.PAID_PENDING_JOURNEY,
            ),
        ).update(
            status=Payment.Status.SUCCESS,
            mpesa_receipt_number=result.mpesa_receipt_number or payment.mpesa_receipt_number,
            result_code=result.result_code,
            result_desc=result.result_desc,
            completed_at=now,
            updated_at=now,
        )
        if not claimed:
            return payment

        from journeys.services import create_journey_session, end_journey, get_active_journey

        active_journey = get_active_journey(payment.passenger)
        if active_journey:
            try:
                paid_link = active_journey.payment
            except (AttributeError, Payment.DoesNotExist):
                paid_link = None
            if (
                active_journey.trip_id == trip.pk
                and active_journey.destination_stage_id == payment.destination_stage_id
                and paid_link is not None
                and paid_link.status == Payment.Status.SUCCESS
            ):
                return payment
            end_journey(active_journey)

        payment.journey = create_journey_session(
            payment.passenger, trip, payment.destination_stage
        )
        payment.save(update_fields=["journey", "updated_at"])
        return payment

    if payment.status == Payment.Status.SUCCESS or payment.journey_id:
        return payment
    if payment.status not in (
        Payment.Status.PENDING,
        Payment.Status.TIMED_OUT,
    ):
        return payment

    if result.outcome == "cancelled":
        payment.status = Payment.Status.CANCELLED
    elif result.outcome == "timeout":
        payment.status = Payment.Status.TIMED_OUT
    elif result.outcome == "processing":
        if payment.expires_at and timezone.now() >= payment.expires_at:
            payment.status = Payment.Status.TIMED_OUT
    else:
        payment.status = Payment.Status.FAILED
    payment.result_code = result.result_code
    payment.result_desc = result.result_desc
    payment.completed_at = timezone.now()
    payment.save(update_fields=[
        "status", "result_code", "result_desc", "completed_at", "updated_at",
    ])
    return payment


@transaction.atomic
def reconcile_pending_payment(payment):
    """Query a checkout-backed pending payment once and apply supplier evidence."""
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if not payment.checkout_request_id:
        return payment
    if payment.status not in (
        Payment.Status.PENDING,
        Payment.Status.TIMED_OUT,
        Payment.Status.PAID_PENDING_JOURNEY,
    ):
        return payment

    try:
        result = mpesa.stk_query(payment)
    except mpesa.MpesaQueryError:
        if payment.status == Payment.Status.PENDING and payment.expires_at:
            if timezone.now() >= payment.expires_at:
                payment.status = Payment.Status.TIMED_OUT
                payment.result_desc = "STK Query could not verify a terminal result."
                payment.completed_at = timezone.now()
                payment.save(update_fields=[
                    "status", "result_desc", "completed_at", "updated_at"
                ])
        return payment

    return apply_query_result(payment, result)
