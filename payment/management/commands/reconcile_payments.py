import logging

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from payment.models import Payment
from payment.services import reconcile_pending_payment


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Reconcile stale M-Pesa payment attempts without exposing payment secrets."

    def handle(self, *args, **options):
        now = timezone.now()

        with transaction.atomic():
            stale_unknown_ids = list(
                Payment.objects.select_for_update().filter(
                    status=Payment.Status.INITIATION_UNKNOWN,
                    expires_at__isnull=False,
                    expires_at__lte=now,
                ).values_list("pk", flat=True)
            )
            for payment_id in stale_unknown_ids:
                updated = Payment.objects.filter(
                    pk=payment_id,
                    status=Payment.Status.INITIATION_UNKNOWN,
                ).update(
                    status=Payment.Status.TIMED_OUT,
                    result_desc="Payment initiation was never verified.",
                    completed_at=now,
                    updated_at=now,
                )
                if updated:
                    logger.info("Payment %s moved to timed_out after initiation expiry", payment_id)

        stale_pending_ids = list(
            Payment.objects.filter(
                status=Payment.Status.PENDING,
                checkout_request_id__isnull=False,
                expires_at__isnull=False,
                expires_at__lte=now,
            ).values_list("pk", flat=True)
        )
        for payment_id in stale_pending_ids:
            payment = Payment.objects.select_related(
                "passenger", "trip", "origin_stage", "destination_stage", "fare_rule"
            ).filter(pk=payment_id).first()
            if payment is None:
                continue
            reconcile_pending_payment(payment)
            payment.refresh_from_db()
            logger.info("Payment %s reconciliation completed with status %s", payment_id, payment.status)

        self.stdout.write(
            self.style.SUCCESS(
                f"Reconciled {len(stale_unknown_ids)} initiation-unknown and "
                f"{len(stale_pending_ids)} pending payments."
            )
        )
