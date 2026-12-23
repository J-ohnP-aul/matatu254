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
