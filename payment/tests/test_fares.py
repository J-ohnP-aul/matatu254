from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from fleet.models import Matatu
from payment.fares import derive_origin_stage, resolve_fare_rule
from payment.models import FareRule
from r_outes.models import Route, Stage
from trips.models import ActiveTrip


class FareDerivationTests(TestCase):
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
        self.foreign_stage = Stage.objects.create(
            route=self.other_route, name="Foreign", sequence_order=1,
            latitude=-1.280000, longitude=36.820000,
        )
        self.matatu = Matatu.objects.create(registration_number="KAA 300C", operator="Test")
        self.trip = ActiveTrip.objects.create(
            matatu=self.matatu, route=self.route, status=ActiveTrip.Status.ACTIVE,
            current_latitude=-1.280000, current_longitude=36.820000,
            last_ping_at=timezone.now(),
        )

    def set_gps(self, latitude, longitude, age_seconds=0):
        self.trip.current_latitude = latitude
        self.trip.current_longitude = longitude
        self.trip.last_ping_at = timezone.now() - timedelta(seconds=age_seconds)
        self.trip.save(update_fields=["current_latitude", "current_longitude", "last_ping_at"])

    def test_missing_gps_blocks_origin_derivation(self):
        self.trip.current_latitude = None
        self.trip.current_longitude = None
        self.trip.last_ping_at = None
        self.trip.save(update_fields=["current_latitude", "current_longitude", "last_ping_at"])
        self.assertIsNone(derive_origin_stage(self.trip))

    def test_stale_gps_blocks_origin_derivation(self):
        self.set_gps(-1.280000, 36.820000, age_seconds=61)
        self.assertIsNone(derive_origin_stage(self.trip))

    def test_vehicle_at_first_stage_derives_first_stage(self):
        self.set_gps(-1.280000, 36.820000)
        self.assertEqual(derive_origin_stage(self.trip), self.stage_a)

    def test_vehicle_between_stages_derives_last_passed_stage(self):
        # Between A (-1.280) and B (-1.290): 1.285 has not reached B yet.
        self.set_gps(-1.285000, 36.820000)
        self.assertEqual(derive_origin_stage(self.trip), self.stage_a)
        # Between B (-1.290) and C (-1.300): 1.295 has passed B.
        self.set_gps(-1.295000, 36.820000)
        self.assertEqual(derive_origin_stage(self.trip), self.stage_b)

    def test_vehicle_far_off_corridor_is_not_snapped_to_nearest_stage(self):
        self.set_gps(-1.280000, 37.000000)
        self.assertIsNone(derive_origin_stage(self.trip))

    def test_directed_fare_lookup_requires_active_exact_rule(self):
        self.set_gps(-1.280000, 36.820000)
        FareRule.objects.create(
            origin_stage=self.stage_b, destination_stage=self.stage_c, amount=Decimal("30")
        )
        self.assertIsNone(resolve_fare_rule(self.trip, self.stage_c))
        rule = FareRule.objects.create(
            origin_stage=self.stage_a, destination_stage=self.stage_c, amount=Decimal("50")
        )
        self.assertEqual(resolve_fare_rule(self.trip, self.stage_c), rule)
        rule.active = False
        rule.save(update_fields=["active"])
        self.assertIsNone(resolve_fare_rule(self.trip, self.stage_c))

    def test_destination_outside_route_or_behind_origin_is_blocked(self):
        self.set_gps(-1.295000, 36.820000)
        FareRule.objects.create(
            origin_stage=self.stage_b, destination_stage=self.foreign_stage, amount=Decimal("50")
        )
        FareRule.objects.create(
            origin_stage=self.stage_b, destination_stage=self.stage_a, amount=Decimal("50")
        )
        self.assertIsNone(resolve_fare_rule(self.trip, self.foreign_stage))
        self.assertIsNone(resolve_fare_rule(self.trip, self.stage_a))
