from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from fleet.models import Matatu
from journeys.models import JourneySession
from payment import mpesa
from payment.models import FareRule, Payment
from r_outes.models import Route, Stage
from trips.models import ActiveTrip


class PaymentInitiationTests(TestCase):
    def setUp(self):
        self.route = Route.objects.create(name="Nairobi–Thika")
        self.stage_a = Stage.objects.create(
            route=self.route, name="Stage A", sequence_order=1,
            latitude=-1.280000, longitude=36.820000,
        )
        self.stage_b = Stage.objects.create(
            route=self.route, name="Stage B", sequence_order=2,
            latitude=-1.290000, longitude=36.820000,
        )
        self.rule = FareRule.objects.create(
            origin_stage=self.stage_a, destination_stage=self.stage_b, amount=Decimal("30")
        )
        self.passenger = User.objects.create_user(
            username="rider", email="rider@example.com", password="pass12345",
            phone_number="0712345678",
        )
        self.matatu = Matatu.objects.create(registration_number="KAA 600F", operator="Test")
        self.trip = ActiveTrip.objects.create(
            matatu=self.matatu, route=self.route, status=ActiveTrip.Status.ACTIVE,
            current_latitude=-1.280000, current_longitude=36.820000,
            last_ping_at=timezone.now(),
        )
        self.payment = Payment.objects.create(
            passenger=self.passenger, trip=self.trip,
            origin_stage=self.stage_a, destination_stage=self.stage_b,
            fare_rule=self.rule, amount=Decimal("30"),
            status=Payment.Status.DRAFT,
        )
        self.client.force_login(self.passenger)

    def confirm(self):
        return self.client.post(
            reverse("payment:payment-start", args=[self.payment.pk]),
            {"phone_number": "+254 712 345 678", "confirm": "on"},
        )

    def select_destination(self):
        return self.client.post(
            reverse("journeys:select-destination", args=[self.trip.pk]),
            {"destination_stage_id": self.stage_b.pk},
        )

    def test_confirmed_phone_sends_stk_push_and_marks_pending(self):
        with patch("payment.mpesa.stk_push", return_value=("ws_CO_1", "ws_MERCHANT_1")):
            response = self.confirm()
        self.assertRedirects(
            response, reverse("payment:payment-status", args=[self.payment.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(response["Cache-Control"], "no-store")
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.assertEqual(self.payment.phone_number, "254712345678")
        self.assertEqual(self.payment.checkout_request_id, "ws_CO_1")
        self.assertEqual(self.payment.merchant_request_id, "ws_MERCHANT_1")
        self.assertIsNotNone(self.payment.initiated_at)
        self.assertAlmostEqual(
            self.payment.expires_at, timezone.now() + timedelta(minutes=3),
            delta=timedelta(seconds=10),
        )
        self.passenger.refresh_from_db()
        self.assertEqual(self.passenger.phone_number, "0712345678")
        self.assertEqual(JourneySession.objects.count(), 0)

    def test_definite_rejection_marks_failed_and_allows_retry(self):
        with patch("payment.mpesa.stk_push", side_effect=mpesa.MpesaInitiationError("Rejected")):
            response = self.confirm()
        self.assertEqual(response.status_code, 302)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.FAILED)
        self.assertEqual(self.payment.result_desc, "Rejected")
        self.assertIsNone(self.payment.checkout_request_id)
        self.assertEqual(JourneySession.objects.count(), 0)
        self.select_destination()
        self.assertEqual(Payment.objects.filter(status=Payment.Status.DRAFT).count(), 1)

    def test_unknown_initiation_blocks_until_expiry_then_times_out(self):
        with patch("payment.mpesa.stk_push", side_effect=mpesa.MpesaInitiationUnknownError("timeout")):
            self.confirm()
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.INITIATION_UNKNOWN)
        self.assertAlmostEqual(
            self.payment.expires_at, timezone.now() + timedelta(minutes=3),
            delta=timedelta(seconds=10),
        )
        self.assertEqual(JourneySession.objects.count(), 0)

        self.select_destination()
        self.assertEqual(Payment.objects.count(), 1)

        self.payment.expires_at = timezone.now() - timedelta(seconds=1)
        self.payment.save(update_fields=["expires_at"])
        self.select_destination()
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.TIMED_OUT)
        self.assertIn("never verified", self.payment.result_desc.lower())
        self.assertEqual(Payment.objects.filter(status=Payment.Status.DRAFT).count(), 1)
        self.assertEqual(JourneySession.objects.count(), 0)
