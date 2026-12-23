from decimal import Decimal

from django.contrib.admin.sites import site
from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from fleet.models import Matatu
from payment.admin import FareRuleAdmin, PaymentAdmin
from payment.models import FareRule, Payment
from r_outes.models import Route, Stage
from trips.models import ActiveTrip


class PaymentAdminTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="pass12345"
        )
        self.client.force_login(self.admin_user)
        self.route = Route.objects.create(name="Thika Road")
        self.stage_a = Stage.objects.create(
            route=self.route, name="Stage A", sequence_order=1,
            latitude=-1.280000, longitude=36.820000,
        )
        self.stage_b = Stage.objects.create(
            route=self.route, name="Stage B", sequence_order=2,
            latitude=-1.290000, longitude=36.830000,
        )
        self.fare_rule = FareRule.objects.create(
            origin_stage=self.stage_a, destination_stage=self.stage_b, amount=Decimal("50")
        )
        self.passenger = User.objects.create_user(
            username="rider", email="rider@example.com", password="pass12345"
        )
        self.matatu = Matatu.objects.create(registration_number="KAA 200B", operator="Test")
        self.trip = ActiveTrip.objects.create(
            matatu=self.matatu, route=self.route, status=ActiveTrip.Status.ACTIVE,
        )
        self.payment = Payment.objects.create(
            passenger=self.passenger, trip=self.trip,
            origin_stage=self.stage_a, destination_stage=self.stage_b,
            fare_rule=self.fare_rule, amount=Decimal("50"),
            status=Payment.Status.INITIATION_UNKNOWN,
            result_desc="Unverified initiation",
        )

    def test_payment_admin_is_read_only_and_shows_reconciliation_states(self):
        model_admin = site._registry[Payment]
        self.assertIsInstance(model_admin, PaymentAdmin)
        self.assertFalse(model_admin.has_add_permission(self.client.get("/")))
        obj = self.payment
        self.assertFalse(model_admin.has_change_permission(self.client.get("/"), obj))
        self.assertFalse(model_admin.has_delete_permission(self.client.get("/"), obj))

        changelist = self.client.get(reverse("admin:payment_payment_changelist"))
        self.assertEqual(changelist.status_code, 200)
        self.assertContains(changelist, "Initiation unknown")
        self.assertContains(changelist, "Paid, pending journey")
        self.assertContains(changelist, "Unverified initiation")

        detail = self.client.get(reverse("admin:payment_payment_change", args=[obj.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertNotContains(detail, 'name="status"')

    def test_payment_admin_add_is_forbidden(self):
        response = self.client.get(reverse("admin:payment_payment_add"))
        self.assertEqual(response.status_code, 403)

    def test_fare_rule_admin_is_editable(self):
        model_admin = site._registry[FareRule]
        self.assertIsInstance(model_admin, FareRuleAdmin)
        add_url = reverse("admin:payment_farerule_add")
        self.assertContains(self.client.get(add_url), 'name="amount"')
        response = self.client.post(add_url, {
            "origin_stage": self.stage_b.pk,
            "destination_stage": self.stage_a.pk,
            "amount": "30",
            "active": "on",
        })
        self.assertEqual(response.status_code, 302)
        rule = FareRule.objects.get(origin_stage=self.stage_b, destination_stage=self.stage_a)
        self.assertEqual(rule.amount, Decimal("30"))

        change_url = reverse("admin:payment_farerule_change", args=[rule.pk])
        self.client.post(change_url, {
            "origin_stage": self.stage_b.pk,
            "destination_stage": self.stage_a.pk,
            "amount": "40",
            "active": "on",
        })
        rule.refresh_from_db()
        self.assertEqual(rule.amount, Decimal("40"))
