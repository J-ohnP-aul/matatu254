from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from accounts.models import User
from fleet.models import Matatu
from journeys.models import JourneySession
from payment.models import FareRule, Payment
from r_outes.models import Route, Stage
from trips.models import ActiveTrip


class PaymentModelTests(TestCase):
    def setUp(self):
        self.route = Route.objects.create(name="Nairobi–Thika")
        self.stage_a = Stage.objects.create(
            route=self.route, name="Stage A", sequence_order=1,
            latitude=-1.280000, longitude=36.820000,
        )
        self.stage_b = Stage.objects.create(
            route=self.route, name="Stage B", sequence_order=2,
            latitude=-1.290000, longitude=36.830000,
        )
        self.passenger = User.objects.create_user(
            username="passenger1", email="p1@example.com", password="pass12345"
        )
        self.matatu = Matatu.objects.create(registration_number="KAA 100A", operator="Test")
        self.trip = ActiveTrip.objects.create(
            matatu=self.matatu, route=self.route, status=ActiveTrip.Status.ACTIVE,
            current_latitude=-1.280000, current_longitude=36.820000,
        )
        self.fare_rule = FareRule.objects.create(
            origin_stage=self.stage_a, destination_stage=self.stage_b, amount=Decimal("50")
        )

    def make_payment(self, **overrides):
        fields = dict(
            passenger=self.passenger,
            trip=self.trip,
            origin_stage=self.stage_a,
            destination_stage=self.stage_b,
            fare_rule=self.fare_rule,
            amount=Decimal("50"),
        )
        fields.update(overrides)
        return Payment.objects.create(**fields)

    def test_duplicate_active_fare_rule_for_same_direction_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                FareRule.objects.create(
                    origin_stage=self.stage_a,
                    destination_stage=self.stage_b,
                    amount=Decimal("60"),
                    active=True,
                )

    def test_inactive_fare_rule_does_not_block_reverse_or_inactive_duplicate(self):
        inactive = FareRule.objects.create(
            origin_stage=self.stage_a, destination_stage=self.stage_b,
            amount=Decimal("60"), active=False,
        )
        self.assertEqual(inactive.active, False)
        FareRule.objects.create(
            origin_stage=self.stage_b, destination_stage=self.stage_a,
            amount=Decimal("50"),
        )
        inactive.active = True
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                inactive.save()

    def test_fare_amount_must_be_whole_shillings_at_least_one(self):
        for bad_amount in (Decimal("0"), Decimal("0.50"), Decimal("1.50")):
            rule = FareRule(
                origin_stage=self.stage_b, destination_stage=self.stage_a,
                amount=bad_amount,
            )
            with self.subTest(amount=bad_amount):
                with self.assertRaises(ValidationError):
                    rule.full_clean()
        for good_amount in (Decimal("1"), Decimal("50")):
            rule = FareRule(
                origin_stage=self.stage_b, destination_stage=self.stage_a,
                amount=good_amount,
            )
            with self.subTest(amount=good_amount):
                rule.full_clean()

    def test_only_one_draft_pending_or_unknown_payment_per_passenger(self):
        self.make_payment(status=Payment.Status.DRAFT)
        for blocked_status in (Payment.Status.PENDING, Payment.Status.INITIATION_UNKNOWN, Payment.Status.DRAFT):
            with self.subTest(status=blocked_status):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        self.make_payment(status=blocked_status)
        self.make_payment(status=Payment.Status.FAILED)
        Payment.objects.filter(passenger=self.passenger, status=Payment.Status.DRAFT).update(
            status=Payment.Status.FAILED
        )
        self.make_payment(status=Payment.Status.INITIATION_UNKNOWN)

    def test_checkout_and_merchant_ids_are_unique_when_present(self):
        self.make_payment(
            status=Payment.Status.PENDING,
            checkout_request_id="ws_CO_1",
            merchant_request_id="ws_MERCHANT_1",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_payment(
                    status=Payment.Status.FAILED,
                    checkout_request_id="ws_CO_1",
                    merchant_request_id="ws_MERCHANT_2",
                )
        self.make_payment(status=Payment.Status.FAILED)
        self.make_payment(status=Payment.Status.CANCELLED)

    def test_draft_allows_blank_phone_number(self):
        payment = self.make_payment(status=Payment.Status.DRAFT, phone_number="")
        payment.full_clean()

    def test_journey_link_is_one_to_one_and_sets_null_on_delete(self):
        journey = JourneySession.objects.create(
            passenger=self.passenger, trip=self.trip,
            destination_stage=self.stage_b,
        )
        payment = self.make_payment(status=Payment.Status.SUCCESS, journey=journey)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_payment(status=Payment.Status.SUCCESS, journey=journey)
        journey.delete()
        payment.refresh_from_db()
        self.assertIsNone(payment.journey_id)

    def test_protected_foreign_keys_prevent_deleting_referenced_records(self):
        self.make_payment(status=Payment.Status.SUCCESS)
        for deleter in (
            lambda: self.passenger.delete(),
            lambda: self.trip.delete(),
            lambda: self.stage_a.delete(),
            lambda: self.fare_rule.delete(),
        ):
            with self.assertRaises(ProtectedError):
                with transaction.atomic():
                    deleter()

    def test_required_status_choices_are_accepted(self):
        expected = {
            "draft", "pending", "initiation_unknown", "success",
            "failed", "cancelled", "timed_out", "paid_pending_journey",
        }
        self.assertEqual({value for value, _ in Payment.Status.choices}, expected)
        for status in expected:
            with self.subTest(status=status):
                Payment.objects.filter(passenger=self.passenger).update(status=Payment.Status.FAILED)
                payment = self.make_payment(status=status)
                self.assertEqual(payment.status, status)
