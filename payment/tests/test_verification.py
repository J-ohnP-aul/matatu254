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


class PaymentVerificationTests(TestCase):
    def setUp(self):
        self.passenger = User.objects.create_user(
            username="rider", password="pass12345", phone_number="0712345678"
        )
        self.other_passenger = User.objects.create_user(
            username="other", password="pass12345"
        )
        self.route = Route.objects.create(name="Verification Route")
        self.origin = Stage.objects.create(
            route=self.route, name="Origin", sequence_order=1,
            latitude=-1.280000, longitude=36.820000,
        )
        self.destination = Stage.objects.create(
            route=self.route, name="Destination", sequence_order=2,
            latitude=-1.290000, longitude=36.820000,
        )
        self.fare = FareRule.objects.create(
            origin_stage=self.origin, destination_stage=self.destination,
            amount=Decimal("50"),
        )
        self.matatu = Matatu.objects.create(registration_number="KAA 700G", operator="Test")
        self.trip = ActiveTrip.objects.create(
            matatu=self.matatu, route=self.route, status=ActiveTrip.Status.ACTIVE,
        )
        self.payment = Payment.objects.create(
            passenger=self.passenger,
            trip=self.trip,
            origin_stage=self.origin,
            destination_stage=self.destination,
            fare_rule=self.fare,
            amount=Decimal("50"),
            phone_number="254712345678",
            status=Payment.Status.PENDING,
            checkout_request_id="ws_CO_VERIFY",
            merchant_request_id="ws_MERCHANT_VERIFY",
            initiated_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(minutes=3),
        )
        self.client.force_login(self.passenger)

    def query_success(self):
        return mpesa.QueryResult(
            outcome="success",
            result_code="0",
            result_desc="Success",
            mpesa_receipt_number="QKJ3A7B2C1",
            amount=Decimal("50"),
            phone_number="254712345678",
        )

    def test_query_success_creates_exactly_one_journey(self):
        with patch("payment.mpesa.stk_query", return_value=self.query_success()):
            response = self.client.get(
                reverse("payment:payment-status-json", args=[self.payment.pk])
            )
        self.assertEqual(response.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.SUCCESS)
        self.assertEqual(self.payment.mpesa_receipt_number, "QKJ3A7B2C1")
        self.assertEqual(JourneySession.objects.filter(passenger=self.passenger).count(), 1)
        journey = JourneySession.objects.get(passenger=self.passenger)
        self.assertEqual(journey.trip, self.trip)
        self.assertEqual(journey.destination_stage, self.destination)
        self.assertEqual(self.payment.journey, journey)

        with patch("payment.mpesa.stk_query", return_value=self.query_success()):
            response = self.client.get(
                reverse("payment:payment-status-json", args=[self.payment.pk])
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(JourneySession.objects.filter(passenger=self.passenger).count(), 1)

    def test_processing_query_leaves_payment_pending(self):
        processing = mpesa.QueryResult(
            outcome="processing", result_code="999", result_desc="Processing"
        )
        with patch("payment.mpesa.stk_query", return_value=processing):
            response = self.client.get(
                reverse("payment:payment-status-json", args=[self.payment.pk])
            )
        self.assertEqual(response.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.assertEqual(JourneySession.objects.count(), 0)

    def test_query_success_after_trip_ended_marks_paid_pending_journey(self):
        self.trip.status = ActiveTrip.Status.COMPLETED
        self.trip.save(update_fields=["status"])
        with patch("payment.mpesa.stk_query", return_value=self.query_success()):
            response = self.client.get(
                reverse("payment:payment-status-json", args=[self.payment.pk])
            )
        self.assertEqual(response.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PAID_PENDING_JOURNEY)
        self.assertIsNone(self.payment.journey)
        self.assertEqual(JourneySession.objects.count(), 0)

    def test_forged_callback_with_wrong_checkout_id_changes_nothing(self):
        payload = {
            "Body": {"stkCallback": {
                "MerchantRequestID": "wrong-merchant",
                "CheckoutRequestID": "ws_CO_FORGED",
                "ResultCode": 0,
                "ResultDesc": "Success",
            }}
        }
        response = self.client.post(
            reverse("payment:mpesa-callback"), payload,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.assertEqual(JourneySession.objects.count(), 0)

    def test_callback_success_still_requires_query_verification(self):
        payload = {
            "Body": {"stkCallback": {
                "MerchantRequestID": "ws_MERCHANT_VERIFY",
                "CheckoutRequestID": "ws_CO_VERIFY",
                "ResultCode": 0,
                "ResultDesc": "Success",
            }}
        }
        with patch("payment.mpesa.stk_query", return_value=self.query_success()) as query:
            response = self.client.post(
                reverse("payment:mpesa-callback"), payload,
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 200)
        query.assert_called_once()
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.SUCCESS)
        self.assertEqual(JourneySession.objects.count(), 1)

    def test_status_json_is_owner_only_and_no_store(self):
        response = self.client.get(
            reverse("payment:payment-status-json", args=[self.payment.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertIn("status", response.json())

        self.client.force_login(self.other_passenger)
        response = self.client.get(
            reverse("payment:payment-status-json", args=[self.payment.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_duplicate_callback_and_query_create_one_journey(self):
        payload = {
            "Body": {"stkCallback": {
                "MerchantRequestID": "ws_MERCHANT_VERIFY",
                "CheckoutRequestID": "ws_CO_VERIFY",
                "ResultCode": 0,
                "ResultDesc": "Success",
            }}
        }
        with patch("payment.mpesa.stk_query", return_value=self.query_success()), patch(
            "payment.mpesa.requests.post", return_value=None
        ):
            first = self.client.post(
                reverse("payment:mpesa-callback"), payload,
                content_type="application/json",
            )
            second = self.client.post(
                reverse("payment:mpesa-callback"), payload,
                content_type="application/json",
            )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(JourneySession.objects.count(), 1)
        self.assertEqual(self.payment.status, Payment.Status.SUCCESS)

    def test_query_cancelled_marks_cancelled_without_journey(self):
        cancelled = mpesa.QueryResult(
            outcome="cancelled", result_code="1032", result_desc="Cancelled"
        )
        with patch("payment.mpesa.stk_query", return_value=cancelled):
            response = self.client.get(
                reverse("payment:payment-status-json", args=[self.payment.pk])
            )
        self.assertEqual(response.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.CANCELLED)
        self.assertEqual(JourneySession.objects.count(), 0)

    def test_success_closes_previous_active_journey_atomically(self):
        previous = JourneySession.objects.create(
            passenger=self.passenger,
            trip=ActiveTrip.objects.create(
                matatu=Matatu.objects.create(registration_number="KAA 701H", operator="Test"),
                route=Route.objects.create(name="Previous Route"),
                status=ActiveTrip.Status.ACTIVE,
            ),
            destination_stage=Stage.objects.create(
                route=Route.objects.create(name="Unused Previous Route"),
                name="Old Destination", sequence_order=1,
                latitude=-1.270000, longitude=36.810000,
            ),
            status=JourneySession.Status.IN_TRANSIT,
        )
        with patch("payment.mpesa.stk_query", return_value=self.query_success()):
            self.client.get(reverse("payment:payment-status-json", args=[self.payment.pk]))
        previous.refresh_from_db()
        self.assertEqual(previous.status, JourneySession.Status.ENDED)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.SUCCESS)
        self.assertEqual(JourneySession.objects.filter(status=JourneySession.Status.DESTINATION_SELECTED).count(), 1)

    def test_query_success_after_trip_ended_keeps_previous_journey_open(self):
        previous_trip = ActiveTrip.objects.create(
            matatu=Matatu.objects.create(registration_number="KAA 702I", operator="Test"),
            route=Route.objects.create(name="Old Active Route"),
            status=ActiveTrip.Status.ACTIVE,
        )
        previous = JourneySession.objects.create(
            passenger=self.passenger,
            trip=previous_trip,
            destination_stage=Stage.objects.create(
                route=previous_trip.route,
                name="Old Destination", sequence_order=1,
                latitude=-1.270000, longitude=36.810000,
            ),
            status=JourneySession.Status.IN_TRANSIT,
        )
        self.trip.status = ActiveTrip.Status.COMPLETED
        self.trip.save(update_fields=["status"])
        with patch("payment.mpesa.stk_query", return_value=self.query_success()):
            self.client.get(reverse("payment:payment-status-json", args=[self.payment.pk]))
        previous.refresh_from_db()
        self.assertNotEqual(previous.status, JourneySession.Status.ENDED)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PAID_PENDING_JOURNEY)

    def test_query_amount_mismatch_creates_no_journey(self):
        mismatch = mpesa.QueryResult(
            outcome="success", result_code="0", result_desc="Success",
            amount=Decimal("49"), phone_number="254712345678",
        )
        with patch("payment.mpesa.stk_query", return_value=mismatch):
            self.client.get(reverse("payment:payment-status-json", args=[self.payment.pk]))
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.assertIn("amount", self.payment.result_desc.lower())
        self.assertEqual(JourneySession.objects.count(), 0)

    def test_late_query_success_after_timeout_creates_one_journey(self):
        self.payment.status = Payment.Status.TIMED_OUT
        self.payment.save(update_fields=["status"])
        with patch("payment.mpesa.stk_query", return_value=self.query_success()):
            self.client.get(reverse("payment:payment-status-json", args=[self.payment.pk]))
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.SUCCESS)
        self.assertEqual(JourneySession.objects.count(), 1)

    def test_callback_amount_mismatch_changes_nothing(self):
        payload = {
            "Body": {"stkCallback": {
                "MerchantRequestID": "ws_MERCHANT_VERIFY",
                "CheckoutRequestID": "ws_CO_VERIFY",
                "ResultCode": 0,
                "ResultDesc": "Success",
                "CallbackMetadata": {"Item": [
                    {"Name": "Amount", "Value": 49},
                    {"Name": "PhoneNumber", "Value": 254712345678},
                ]},
            }}
        }
        response = self.client.post(
            reverse("payment:mpesa-callback"), payload,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.assertEqual(JourneySession.objects.count(), 0)

    def test_callback_cancellation_is_terminal_without_creating_journey(self):
        payload = {
            "Body": {"stkCallback": {
                "MerchantRequestID": "ws_MERCHANT_VERIFY",
                "CheckoutRequestID": "ws_CO_VERIFY",
                "ResultCode": 1032,
                "ResultDesc": "Cancelled",
            }}
        }
        with patch("payment.mpesa.stk_query") as query:
            response = self.client.post(
                reverse("payment:mpesa-callback"), payload,
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 200)
        query.assert_not_called()
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.CANCELLED)
        self.assertEqual(JourneySession.objects.count(), 0)

    def test_callback_without_merchant_id_is_rejected(self):
        payload = {
            "Body": {"stkCallback": {
                "CheckoutRequestID": "ws_CO_VERIFY",
                "ResultCode": 0,
                "ResultDesc": "Success",
            }}
        }
        response = self.client.post(
            reverse("payment:mpesa-callback"), payload,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PENDING)

    def test_processing_query_after_expiry_marks_timed_out(self):
        self.payment.expires_at = timezone.now() - timezone.timedelta(seconds=1)
        self.payment.save(update_fields=["expires_at"])
        processing = mpesa.QueryResult(
            outcome="processing", result_code="999", result_desc="Processing"
        )
        with patch("payment.mpesa.stk_query", return_value=processing):
            response = self.client.get(
                reverse("payment:payment-status-json", args=[self.payment.pk])
            )
        self.assertEqual(response.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.TIMED_OUT)

    def test_callback_rejects_oversized_body(self):
        payload = b"{" + (b" " * 70_000) + b"}"
        response = self.client.post(
            reverse("payment:mpesa-callback"), payload,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 413)

    def test_terminal_callback_cannot_overwrite_success(self):
        journey = JourneySession.objects.create(
            passenger=self.passenger,
            trip=self.trip,
            destination_stage=self.destination,
            status=JourneySession.Status.DESTINATION_SELECTED,
        )
        self.payment.status = Payment.Status.SUCCESS
        self.payment.journey = journey
        self.payment.save(update_fields=["status", "journey"])

        payload = {
            "Body": {"stkCallback": {
                "MerchantRequestID": "ws_MERCHANT_VERIFY",
                "CheckoutRequestID": "ws_CO_VERIFY",
                "ResultCode": 1032,
                "ResultDesc": "Cancelled",
            }}
        }
        response = self.client.post(
            reverse("payment:mpesa-callback"), payload,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.SUCCESS)
        self.assertEqual(JourneySession.objects.count(), 1)

    def test_success_resumes_existing_paid_same_trip_journey(self):
        existing_journey = JourneySession.objects.create(
            passenger=self.passenger,
            trip=self.trip,
            destination_stage=self.destination,
            status=JourneySession.Status.DESTINATION_SELECTED,
        )
        existing_payment = Payment.objects.create(
            passenger=self.passenger,
            trip=self.trip,
            origin_stage=self.origin,
            destination_stage=self.destination,
            fare_rule=self.fare,
            amount=Decimal("50"),
            phone_number="254712345678",
            status=Payment.Status.SUCCESS,
            journey=existing_journey,
        )
        with patch("payment.mpesa.stk_query", return_value=self.query_success()):
            self.client.get(reverse("payment:payment-status-json", args=[self.payment.pk]))

        self.payment.refresh_from_db()
        existing_payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.SUCCESS)
        self.assertIsNone(self.payment.journey)
        existing_journey.refresh_from_db()
        self.assertEqual(existing_journey.status, JourneySession.Status.DESTINATION_SELECTED)
        self.assertEqual(JourneySession.objects.count(), 1)

    def test_callback_rejects_non_object_json(self):
        response = self.client.post(
            reverse("payment:mpesa-callback"), [1, 2, 3],
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

    def test_paid_pending_journey_is_not_overwritten_by_late_cancellation(self):
        self.payment.status = Payment.Status.PAID_PENDING_JOURNEY
        self.payment.save(update_fields=["status"])
        payload = {
            "Body": {"stkCallback": {
                "MerchantRequestID": "ws_MERCHANT_VERIFY",
                "CheckoutRequestID": "ws_CO_VERIFY",
                "ResultCode": 1032,
                "ResultDesc": "Cancelled",
            }}
        }
        response = self.client.post(
            reverse("payment:mpesa-callback"), payload,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, Payment.Status.PAID_PENDING_JOURNEY)

    def test_callback_requires_result_code(self):
        payload = {
            "Body": {"stkCallback": {
                "MerchantRequestID": "ws_MERCHANT_VERIFY",
                "CheckoutRequestID": "ws_CO_VERIFY",
                "ResultDesc": "Missing code",
            }}
        }
        response = self.client.post(
            reverse("payment:mpesa-callback"), payload,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
