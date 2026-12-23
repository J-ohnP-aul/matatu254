from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q


def validate_whole_shillings(value):
    if value is not None and value != Decimal(value).to_integral_value():
        raise ValidationError("Fares must be whole shillings.")


class FareRule(models.Model):
    origin_stage = models.ForeignKey(
        "r_outes.Stage",
        on_delete=models.PROTECT,
        related_name="origin_fare_rules",
    )
    destination_stage = models.ForeignKey(
        "r_outes.Stage",
        on_delete=models.PROTECT,
        related_name="destination_fare_rules",
    )
    amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("1")), validate_whole_shillings],
    )
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["origin_stage", "destination_stage"],
                condition=Q(active=True),
                name="unique_active_fare_rule",
            ),
            models.CheckConstraint(
                condition=Q(amount__gte=1),
                name="fare_amount_at_least_one",
            ),
        ]

    def __str__(self):
        return f"{self.origin_stage} -> {self.destination_stage}: KES {self.amount}"


class Payment(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PENDING = "pending", "Pending"
        INITIATION_UNKNOWN = "initiation_unknown", "Initiation unknown"
        SUCCESS = "success", "Success"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"
        TIMED_OUT = "timed_out", "Timed out"
        PAID_PENDING_JOURNEY = "paid_pending_journey", "Paid, pending journey"

    passenger = models.ForeignKey(
        "accounts.User",
        on_delete=models.PROTECT,
        related_name="payments",
    )
    trip = models.ForeignKey(
        "trips.ActiveTrip",
        on_delete=models.PROTECT,
    )
    origin_stage = models.ForeignKey(
        "r_outes.Stage",
        on_delete=models.PROTECT,
        related_name="payment_origins",
    )
    destination_stage = models.ForeignKey(
        "r_outes.Stage",
        on_delete=models.PROTECT,
        related_name="payment_destinations",
    )
    fare_rule = models.ForeignKey(
        FareRule,
        on_delete=models.PROTECT,
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    phone_number = models.CharField(max_length=15, blank=True, default="")
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    checkout_request_id = models.CharField(max_length=64, blank=True, null=True, unique=True)
    merchant_request_id = models.CharField(max_length=64, blank=True, null=True, unique=True)
    mpesa_receipt_number = models.CharField(max_length=64, blank=True, null=True)
    result_code = models.CharField(max_length=16, blank=True)
    result_desc = models.TextField(blank=True)
    journey = models.OneToOneField(
        "journeys.JourneySession",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="payment",
    )
    expires_at = models.DateTimeField(null=True, blank=True)
    initiated_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["passenger"],
                condition=Q(status__in=["draft", "pending", "initiation_unknown"]),
                name="unique_active_payment_per_passenger",
            ),
        ]

    def __str__(self):
        return f"Payment #{self.pk} ({self.status})"
