from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from fleet.models import Matatu
from payment.models import FareRule, Payment
from r_outes.models import Route, Stage
from trips.models import ActiveTrip


class PaymentPassengerUITests(TestCase):
    def setUp(self):
        self.passenger = User.objects.create_user(
            username="phase5-rider", password="pass12345", phone_number="0712345678"
        )
        self.other = User.objects.create_user(
            username="phase5-other", password="pass12345"
        )
        self.route = Route.objects.create(name="Phase 5 Route")
        self.origin = Stage.objects.create(
            route=self.route, name="Phase 5 Origin", sequence_order=1,
            latitude=-1.280000, longitude=36.820000,
        )
        self.destination = Stage.objects.create(
            route=self.route, name="Phase 5 Destination", sequence_order=2,
            latitude=-1.290000, longitude=36.820000,
        )
        self.fare = FareRule.objects.create(
            origin_stage=self.origin,
            destination_stage=self.destination,
            amount=Decimal("50"),
        )
        self.matatu = Matatu.objects.create(registration_number="KAC 505P", operator="Test")
        self.trip = ActiveTrip.objects.create(
            matatu=self.matatu,
            route=self.route,
            status=ActiveTrip.Status.ACTIVE,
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
            checkout_request_id="ws_CO_PHASE5",
            merchant_request_id="ws_MERCHANT_PHASE5",
            initiated_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(minutes=3),
        )
        self.client.force_login(self.passenger)

    def test_status_page_has_payment_details_and_pending_prompt(self):
        self.payment.status = Payment.Status.PENDING
        self.payment.save(update_fields=["status"])
        response = self.client.get(reverse("payment:payment-status", args=[self.payment.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Check your phone for the M-Pesa prompt")
        self.assertContains(response, "KES 50")
        self.assertContains(response, "Phase 5 Origin")
        self.assertContains(response, "Phase 5 Destination")
        self.assertContains(response, "254712345678")
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_status_json_is_owner_only_and_limited(self):
        response = self.client.get(reverse("payment:payment-status-json", args=[self.payment.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {
            "status", "result_desc", "journey_id", "amount", "mpesa_receipt_number",
        })
        self.assertEqual(response["Cache-Control"], "no-store")

        self.client.force_login(self.other)
        response = self.client.get(reverse("payment:payment-status-json", args=[self.payment.pk]))
        self.assertEqual(response.status_code, 404)

    def test_history_and_receipt_are_owner_only(self):
        response = self.client.get(reverse("payment:payment-history"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Payment history")

        self.payment.status = Payment.Status.SUCCESS
        self.payment.mpesa_receipt_number = "QKJ3PHASE5"
        self.payment.save(update_fields=["status", "mpesa_receipt_number"])
        response = self.client.get(reverse("payment:payment-receipt", args=[self.payment.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "QKJ3PHASE5")
        self.assertEqual(response["Cache-Control"], "no-store")

        self.client.force_login(self.other)
        response = self.client.get(reverse("payment:payment-receipt", args=[self.payment.pk]))
        self.assertEqual(response.status_code, 404)

    def test_profile_and_payment_history_links_are_present(self):
        response = self.client.get(reverse("accounts:profile"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("payment:payment-history"))

    def test_service_worker_bypasses_payment_routes_and_has_new_cache(self):
        with open("sw.js", "r", encoding="utf-8") as handle:
            sw = handle.read()
        self.assertIn('requestUrl.pathname.startsWith("/payment/")', sw)
        self.assertIn('"matatu254-pwa-v70"', sw)

    def test_receipt_requires_verified_payment_status(self):
        self.payment.status = Payment.Status.PENDING
        self.payment.save(update_fields=["status"])
        response = self.client.get(reverse("payment:payment-receipt", args=[self.payment.pk]))
        self.assertEqual(response.status_code, 404)
