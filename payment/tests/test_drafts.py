from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from fleet.models import Matatu
from journeys.models import JourneySession
from payment.models import FareRule, Payment
from r_outes.models import Route, Stage
from trips.models import ActiveTrip


class DraftCreationTests(TestCase):
    def setUp(self):
        self.route = Route.objects.create(name="Nairobi–Thika")
        self.other_route = Route.objects.create(name="Ngong Road")
        self.stage_a = Stage.objects.create(
            route=self.route, name="Stage A", sequence_order=1,
            latitude=-1.280000, longitude=36.820000,
        )
        self.stage_b = Stage.objects.create(
            route=self.route, name="Stage B", sequence_order=2,
            latitude=-1.290000, longitude=36.820000,
        )
        self.stage_c = Stage.objects.create(
            route=self.route, name="Stage C", sequence_order=3,
            latitude=-1.300000, longitude=36.820000,
        )
        self.other_stage = Stage.objects.create(
            route=self.other_route, name="Other", sequence_order=1,
            latitude=-1.280000, longitude=36.820000,
        )
        self.rule_ac = FareRule.objects.create(
            origin_stage=self.stage_a, destination_stage=self.stage_c, amount=Decimal("50")
        )
        self.rule_ab = FareRule.objects.create(
            origin_stage=self.stage_a, destination_stage=self.stage_b, amount=Decimal("30")
        )
        self.rule_ca = FareRule.objects.create(
            origin_stage=self.stage_c, destination_stage=self.stage_a, amount=Decimal("50")
        )
        self.passenger = User.objects.create_user(
            username="rider", email="rider@example.com", password="pass12345",
            phone_number="0712345678",
        )
        self.other_user = User.objects.create_user(
            username="other", email="other@example.com", password="pass12345"
        )
        self.matatu = Matatu.objects.create(registration_number="KAA 400D", operator="Test")
        self.trip = ActiveTrip.objects.create(
            matatu=self.matatu, route=self.route, status=ActiveTrip.Status.ACTIVE,
            current_latitude=-1.280000, current_longitude=36.820000,
            last_ping_at=timezone.now(),
        )
        self.client.force_login(self.passenger)

    def select(self, destination_stage, **extra):
        data = {"destination_stage_id": destination_stage.pk}
        data.update(extra)
        return self.client.post(
            reverse("journeys:select-destination", args=[self.trip.pk]), data
        )

    def test_select_destination_creates_phone_less_draft_with_server_amount(self):
        response = self.select(self.stage_c, amount="1", fare_rule=self.rule_ab.pk)
        payment = Payment.objects.get()
        self.assertRedirects(
            response, reverse("payment:payment-start", args=[payment.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(payment.status, Payment.Status.DRAFT)
        self.assertEqual(payment.phone_number, "")
        self.assertEqual(payment.amount, Decimal("50"))
        self.assertEqual(payment.fare_rule, self.rule_ac)
        self.assertEqual(payment.origin_stage, self.stage_a)
        self.assertEqual(payment.destination_stage, self.stage_c)
        self.assertEqual(JourneySession.objects.count(), 0)

    def test_missing_gps_blocks_payment_without_creating_draft_or_journey(self):
        self.trip.current_latitude = None
        self.trip.current_longitude = None
        self.trip.last_ping_at = None
        self.trip.save(update_fields=["current_latitude", "current_longitude", "last_ping_at"])
        response = self.select(self.stage_c)
        self.assertRedirects(
            response, reverse("journeys:trip-stages", args=[self.trip.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(JourneySession.objects.count(), 0)

    def test_missing_fare_rule_blocks_payment_without_creating_draft_or_journey(self):
        self.rule_ac.delete()
        response = self.select(self.stage_c)
        self.assertRedirects(
            response, reverse("journeys:trip-stages", args=[self.trip.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(JourneySession.objects.count(), 0)

    def test_previous_journey_stays_open_when_draft_is_created(self):
        other_trip = ActiveTrip.objects.create(
            matatu=Matatu.objects.create(registration_number="KAA 401D", operator="Test"),
            route=self.other_route, status=ActiveTrip.Status.ACTIVE,
        )
        existing = JourneySession.objects.create(
            passenger=self.passenger, trip=other_trip,
            destination_stage=self.other_stage,
            status=JourneySession.Status.IN_TRANSIT,
        )
        response = self.select(self.stage_c)
        self.assertEqual(response.status_code, 302)
        existing.refresh_from_db()
        self.assertEqual(existing.status, JourneySession.Status.IN_TRANSIT)
        self.assertEqual(JourneySession.objects.count(), 1)
        self.assertEqual(Payment.objects.get().status, Payment.Status.DRAFT)

    def test_choosing_destination_again_cancels_old_draft_and_creates_new_one(self):
        self.select(self.stage_b)
        first = Payment.objects.get()
        response = self.select(self.stage_c)
        first.refresh_from_db()
        self.assertEqual(first.status, Payment.Status.CANCELLED)
        new = Payment.objects.exclude(pk=first.pk).get()
        self.assertEqual(new.status, Payment.Status.DRAFT)
        self.assertEqual(new.destination_stage, self.stage_c)
        self.assertRedirects(
            response, reverse("payment:payment-start", args=[new.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(JourneySession.objects.count(), 0)

    def test_pending_or_unknown_payment_blocks_new_draft(self):
        blocking = Payment.objects.create(
            passenger=self.passenger, trip=self.trip,
            origin_stage=self.stage_a, destination_stage=self.stage_b,
            fare_rule=self.rule_ab, amount=Decimal("30"),
            status=Payment.Status.PENDING,
        )
        response = self.select(self.stage_c)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Payment.objects.count(), 1)
        blocking.status = Payment.Status.INITIATION_UNKNOWN
        blocking.save(update_fields=["status"])
        response = self.select(self.stage_c)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(JourneySession.objects.count(), 0)


class PhoneConfirmationViewTests(TestCase):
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
        self.other_user = User.objects.create_user(
            username="other", email="other@example.com", password="pass12345"
        )
        self.matatu = Matatu.objects.create(registration_number="KAA 402D", operator="Test")
        self.trip = ActiveTrip.objects.create(
            matatu=self.matatu, route=self.route, status=ActiveTrip.Status.ACTIVE,
        )
        self.payment = Payment.objects.create(
            passenger=self.passenger, trip=self.trip,
            origin_stage=self.stage_a, destination_stage=self.stage_b,
            fare_rule=self.rule, amount=Decimal("30"),
            status=Payment.Status.DRAFT,
        )

    def test_start_prefills_profile_phone_and_confirmation_saves_normalized_phone(self):
        self.client.force_login(self.passenger)
        url = reverse("payment:payment-start", args=[self.payment.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "0712345678")
        self.assertContains(response, "30.00")
        self.assertEqual(response["Cache-Control"], "no-store")

        bad = self.client.post(url, {"phone_number": "0712345678"})
        self.assertEqual(bad.status_code, 200)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.phone_number, "")

        seen_phones = []

        def fake_push(payment):
            seen_phones.append(payment.phone_number)
            return ("ws_CO_TEST", "ws_MERCHANT_TEST")

        with patch("payment.mpesa.stk_push", side_effect=fake_push):
            response = self.client.post(
                url, {"phone_number": "+254 712 345 678", "confirm": "on"}
            )
        self.assertRedirects(
            response, reverse("payment:payment-status", args=[self.payment.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(seen_phones, ["254712345678"])
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.phone_number, "254712345678")
        self.assertEqual(self.payment.status, Payment.Status.PENDING)
        self.passenger.refresh_from_db()
        self.assertEqual(self.passenger.phone_number, "0712345678")

    def test_status_shows_payment_details_and_no_store(self):
        self.client.force_login(self.passenger)
        response = self.client.get(reverse("payment:payment-status", args=[self.payment.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertContains(response, "30.00")
        self.assertContains(response, "Stage A")
        self.assertContains(response, "Stage B")

    def test_other_user_cannot_view_start_or_status(self):
        self.client.force_login(self.other_user)
        for name in ("payment:payment-start", "payment:payment-status"):
            with self.subTest(view=name):
                response = self.client.get(reverse(name, args=[self.payment.pk]))
                self.assertEqual(response.status_code, 404)
