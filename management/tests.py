from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from fleet.models import Matatu


class ConductorManagementTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            username="admin",
            password="StrongPass123!",
            role=User.ADMIN,
        )
        self.matatu = Matatu.objects.create(
            registration_number="KCA-001A",
            operator="Test Operator",
        )
        self.conductor = User.objects.create_user(
            username="crew-one",
            password="StrongPass123!",
            role=User.CONDUCTOR,
            phone_number="0700000001",
            matatu=self.matatu,
        )

    def test_conductor_management_requires_admin_role(self):
        passenger = User.objects.create_user(
            username="passenger",
            password="StrongPass123!",
            role=User.PASSANGER,
        )
        self.client.force_login(passenger)
        response = self.client.get(reverse("management:conductor-list"))
        self.assertEqual(response.status_code, 302)

    def test_admin_can_list_search_and_filter_conductors(self):
        self.client.force_login(self.admin)
        url = reverse("management:conductor-list")

        response = self.client.get(url, {"q": "crew-one", "status": "active", "assignment": "assigned"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "crew-one")
        self.assertContains(response, "KCA-001A")
        self.assertContains(response, "CND-")

    def test_admin_can_create_conductor_and_assign_matatu(self):
        self.client.force_login(self.admin)
        matatu = Matatu.objects.create(registration_number="KCA-002B", operator="Test Operator")

        response = self.client.post(reverse("management:conductor-create"), {
            "username": "crew-two",
            "first_name": "Mary",
            "last_name": "Njeri",
            "email": "mary@example.com",
            "phone_number": "0700000002",
            "password1": "StrongPass123!",
            "password2": "StrongPass123!",
            "matatu": matatu.pk,
            "is_active": "on",
        })

        self.assertRedirects(response, reverse("management:conductor-list"))
        conductor = User.objects.get(username="crew-two")
        self.assertEqual(conductor.role, User.CONDUCTOR)
        self.assertEqual(conductor.matatu, matatu)

    def test_duplicate_phone_is_rejected(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("management:conductor-create"), {
            "username": "crew-two",
            "first_name": "",
            "last_name": "",
            "email": "",
            "phone_number": "0700000001",
            "password1": "StrongPass123!",
            "password2": "StrongPass123!",
            "is_active": "on",
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Another account already uses this phone number")

    def test_admin_can_reassign_and_suspend_conductor(self):
        self.client.force_login(self.admin)
        replacement = Matatu.objects.create(registration_number="KCA-003C", operator="Test Operator")

        edit_response = self.client.post(reverse("management:conductor-edit", args=[self.conductor.pk]), {
            "username": "crew-one",
            "first_name": "Crew",
            "last_name": "One",
            "email": "crew@example.com",
            "phone_number": "0700000001",
            "password1": "",
            "password2": "",
            "matatu": replacement.pk,
            "is_active": "on",
        })
        self.assertRedirects(edit_response, reverse("management:conductor-list"))

        self.conductor.refresh_from_db()
        self.assertEqual(self.conductor.matatu, replacement)

        suspend_response = self.client.post(
            reverse("management:conductor-status", args=[self.conductor.pk]),
            {"action": "deactivate"},
        )
        self.assertRedirects(suspend_response, reverse("management:conductor-list"))
        self.conductor.refresh_from_db()
        self.assertFalse(self.conductor.is_active)

    def test_status_action_requires_post(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("management:conductor-status", args=[self.conductor.pk]))
        self.assertEqual(response.status_code, 405)
