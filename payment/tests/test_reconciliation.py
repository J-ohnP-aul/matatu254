from decimal import Decimal
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from fleet.models import Matatu
from journeys.models import JourneySession
from payment.models import FareRule, Payment
from payment import mpesa
from r_outes.models import Route, Stage
from trips.models import ActiveTrip


class PaymentReconciliationTests(TestCase):
    def setUp(self):
        self.passenger = User.objects.create_user(
            username="reconcile-rider", password="pass12345", phone_number="0712345678"
        )
        self.route = Route.objects.create(name="Reconcile Route")
        self.origin = Stage.objects.create(
            route=self.route, name="A", sequence_order=1,
            latitude=-1.280000, longitude=36.820000,
        )
        self.destination = Stage.objects.create(
            route=self.route, name="B", sequence_order=2,
            latitude=-1.290000, longitude=36.820000,
        )
        self.fare = FareRule.objects.create(origin_stage=self.origin, destination_stage=self.destination, amount=Decimal("50"))
        self.matatu = Matatu.objects.create(registration_number="KAR 606R", operator="Test")
        self.trip = ActiveTrip.objects.create(matatu=self.matatu, route=self.route, status=ActiveTrip.Status.ACTIVE)

    def create_payment(self, status):
        return Payment.objects.create(
            passenger=self.passenger,
            trip=self.trip,
            origin_stage=self.origin,
            destination_stage=self.destination,
            fare_rule=self.fare,
            amount=Decimal("50"),
            phone_number="254712345678",
            status=status,
            checkout_request_id="ws_CO_RECON" if status == Payment.Status.PENDING else None,
            merchant_request_id="ws_MERCHANT_RECON" if status == Payment.Status.PENDING else None,
            expires_at=timezone.now() - timezone.timedelta(minutes=1),
            initiated_at=timezone.now() - timezone.timedelta(minutes=4),
        )

    def test_initiation_unknown_past_expiry_becomes_timed_out(self):
        payment = self.create_payment(Payment.Status.INITIATION_UNKNOWN)
        call_command("reconcile_payments", verbosity=0)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.TIMED_OUT)
        self.assertIn("never verified", payment.result_desc.lower())
        self.assertEqual(JourneySession.objects.count(), 0)

    def test_pending_past_window_is_queried(self):
        payment = self.create_payment(Payment.Status.PENDING)
        success = mpesa.QueryResult(
            outcome="success", result_code="0", result_desc="Success",
            mpesa_receipt_number="RECON123", amount=Decimal("50"),
            phone_number="254712345678",
        )
        with patch("payment.mpesa.stk_query", return_value=success) as query:
            call_command("reconcile_payments", verbosity=0)
        query.assert_called_once()
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.SUCCESS)
        self.assertEqual(payment.mpesa_receipt_number, "RECON123")
        self.assertEqual(JourneySession.objects.count(), 1)

    def test_processing_query_leaves_pending(self):
        payment = self.create_payment(Payment.Status.PENDING)
        processing = mpesa.QueryResult(outcome="processing", result_code="999", result_desc="Processing")
        with patch("payment.mpesa.stk_query", return_value=processing):
            call_command("reconcile_payments", verbosity=0)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_query_transport_error_leaves_pending(self):
        payment = self.create_payment(Payment.Status.PENDING)
        with patch("payment.mpesa.stk_query", side_effect=mpesa.MpesaQueryError("down")):
            call_command("reconcile_payments", verbosity=0)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_auth_error_leaves_pending(self):
        payment = self.create_payment(Payment.Status.PENDING)
        with patch("payment.mpesa.stk_query", side_effect=mpesa.MpesaAuthError("auth down")):
            call_command("reconcile_payments", verbosity=0)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_reconciliation_logs_no_phone_or_checkout_identifier(self):
        payment = self.create_payment(Payment.Status.PENDING)
        processing = mpesa.QueryResult(outcome="processing", result_code="999", result_desc="Processing")
        with patch("payment.mpesa.stk_query", return_value=processing), patch(
            "payment.management.commands.reconcile_payments.logger.info"
        ) as log:
            call_command("reconcile_payments", verbosity=0)
        logged = " ".join(str(arg) for call in log.call_args_list for arg in call.args)
        self.assertNotIn(payment.phone_number, logged)
        self.assertNotIn(payment.checkout_request_id, logged)

    def test_terminal_query_result_is_idempotent(self):
        payment = self.create_payment(Payment.Status.PENDING)
        cancelled = mpesa.QueryResult(outcome="cancelled", result_code="1032", result_desc="Cancelled")
        with patch("payment.mpesa.stk_query", return_value=cancelled):
            call_command("reconcile_payments", verbosity=0)
            call_command("reconcile_payments", verbosity=0)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.CANCELLED)
        self.assertEqual(JourneySession.objects.count(), 0)
