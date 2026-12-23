from django import forms
from django.test import SimpleTestCase

from payment.forms import PhoneConfirmForm
from payment.phone import normalize_kenyan_phone


class PhoneNormalizationTests(SimpleTestCase):
    def test_valid_local_and_international_formats_normalise_to_254(self):
        cases = {
            "0712345678": "254712345678",
            "+254712345678": "254712345678",
            "254712345678": "254712345678",
            "712345678": "254712345678",
            "0101234567": "254101234567",
            "+254 101 234 567": "254101234567",
            "0712-345-678": "254712345678",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalize_kenyan_phone(raw), expected)

    def test_invalid_numbers_are_rejected(self):
        for raw in ("", "12345", "0812345678", "0601234567", "254812345678", "25471234567890", "abc"):
            with self.subTest(raw=raw):
                self.assertIsNone(normalize_kenyan_phone(raw))


class PhoneConfirmFormTests(SimpleTestCase):
    def test_form_requires_explicit_confirmation_and_normalises_phone(self):
        form = PhoneConfirmForm(data={"phone_number": "+254 712 345 678", "confirm": "on"})
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["phone_number"], "254712345678")

        no_confirm = PhoneConfirmForm(data={"phone_number": "0712345678"})
        self.assertFalse(no_confirm.is_valid())
        self.assertIn("confirm", no_confirm.errors)

    def test_form_rejects_invalid_phone(self):
        form = PhoneConfirmForm(data={"phone_number": "0812345678", "confirm": "on"})
        self.assertFalse(form.is_valid())
        self.assertIn("phone_number", form.errors)

    def test_form_can_prefill_from_profile_phone(self):
        form = PhoneConfirmForm(initial={"phone_number": "0712345678"})
        self.assertEqual(form.initial["phone_number"], "0712345678")
        self.assertIsInstance(form, forms.Form)
