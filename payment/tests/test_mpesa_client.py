import base64
import re
import time
from decimal import Decimal
from unittest.mock import MagicMock, patch

import requests
from django.test import TestCase, override_settings

from accounts.models import User
from fleet.models import Matatu
from payment import mpesa
from payment.models import FareRule, Payment
from r_outes.models import Route, Stage
from trips.models import ActiveTrip


def fake_response(payload, status_code=200):
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


@override_settings(
    MPESA_BASE_URL="https://sandbox.safaricom.co.ke",
    MPESA_CONSUMER_KEY="test-key",
    MPESA_CONSUMER_SECRET="test-secret",
    MPESA_SHORTCODE="174379",
    MPESA_PASSKEY="test-passkey",
    MPESA_CALLBACK_URL="https://example.com/payment/callback/",
    MPESA_TRANSACTION_TYPE="CustomerPayBillOnline",
)
class MpesaClientTests(TestCase):
    def setUp(self):
        mpesa._cached_token = None
        mpesa._cached_token_expiry = 0.0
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
            origin_stage=self.stage_a, destination_stage=self.stage_b, amount=Decimal("50")
        )
        self.passenger = User.objects.create_user(
            username="rider", email="rider@example.com", password="pass12345"
        )
        self.matatu = Matatu.objects.create(registration_number="KAA 500E", operator="Test")
        self.trip = ActiveTrip.objects.create(
            matatu=self.matatu, route=self.route, status=ActiveTrip.Status.ACTIVE,
        )
        self.payment = Payment.objects.create(
            passenger=self.passenger, trip=self.trip,
            origin_stage=self.stage_a, destination_stage=self.stage_b,
            fare_rule=self.rule, amount=Decimal("50"),
            phone_number="254712345678", status=Payment.Status.DRAFT,
        )

    def tearDown(self):
        mpesa._cached_token = None
        mpesa._cached_token_expiry = 0.0

    def test_token_is_cached_and_refreshed_within_60s_of_expiry(self):
        with patch("payment.mpesa.requests.get") as mock_get:
            mock_get.side_effect = [
                fake_response({"access_token": "tok1", "expires_in": 3600}),
                fake_response({"access_token": "tok2", "expires_in": 3600}),
            ]
            self.assertEqual(mpesa.get_access_token(), "tok1")
            self.assertEqual(mpesa.get_access_token(), "tok1")
            self.assertEqual(mock_get.call_count, 1)
            expected_auth = "Basic " + base64.b64encode(b"test-key:test-secret").decode()
            self.assertEqual(mock_get.call_args.kwargs["headers"]["Authorization"], expected_auth)

            mpesa._cached_token_expiry = time.monotonic() + 30
            self.assertEqual(mpesa.get_access_token(), "tok2")
            self.assertEqual(mock_get.call_count, 2)

    def test_stk_push_uses_server_snapshot_and_returns_supplier_ids(self):
        with patch("payment.mpesa.requests.post") as mock_post:
            mock_post.return_value = fake_response({
                "ResponseCode": "0",
                "CheckoutRequestID": "ws_CO_1",
                "MerchantRequestID": "ws_MERCHANT_1",
            })
            with patch("payment.mpesa.get_access_token", return_value="tok"):
                checkout_id, merchant_id = mpesa.stk_push(self.payment)
        self.assertEqual((checkout_id, merchant_id), ("ws_CO_1", "ws_MERCHANT_1"))
        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], "https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer tok")
        payload = kwargs["json"]
        self.assertEqual(payload["BusinessShortCode"], "174379")
        self.assertEqual(payload["TransactionType"], "CustomerPayBillOnline")
        self.assertEqual(payload["Amount"], 50)
        self.assertEqual(payload["PartyA"], "254712345678")
        self.assertEqual(payload["PartyB"], "174379")
        self.assertEqual(payload["PhoneNumber"], "254712345678")
        self.assertEqual(payload["CallBackURL"], "https://example.com/payment/callback/")
        self.assertRegex(payload["Timestamp"], r"^\d{14}$")
        expected_password = base64.b64encode(
            f"174379test-passkey{payload['Timestamp']}".encode()
        ).decode()
        self.assertEqual(payload["Password"], expected_password)

    def test_stk_push_definite_rejection_raises_initiation_error(self):
        with patch("payment.mpesa.requests.post") as mock_post:
            mock_post.return_value = fake_response({"ResponseCode": "1", "ResponseDescription": "Rejected"})
            with patch("payment.mpesa.get_access_token", return_value="tok"):
                with self.assertRaises(mpesa.MpesaInitiationError):
                    mpesa.stk_push(self.payment)

    def test_stk_push_timeout_raises_initiation_unknown_error(self):
        with patch("payment.mpesa.requests.post", side_effect=requests.Timeout("slow")):
            with patch("payment.mpesa.get_access_token", return_value="tok"):
                with self.assertRaises(mpesa.MpesaInitiationUnknownError):
                    mpesa.stk_push(self.payment)

    def test_stk_push_accepted_response_without_checkout_id_is_unknown(self):
        with patch("payment.mpesa.requests.post") as mock_post:
            mock_post.return_value = fake_response({"ResponseCode": "0"})
            with patch("payment.mpesa.get_access_token", return_value="tok"):
                with self.assertRaises(mpesa.MpesaInitiationUnknownError):
                    mpesa.stk_push(self.payment)

    def test_stk_query_maps_documented_result_codes(self):
        self.payment.checkout_request_id = "ws_CO_1"
        self.payment.save(update_fields=["checkout_request_id"])
        cases = {
            "0": ("success", "QKJ3A7B2C1", "50", "254712345678"),
            "1032": ("cancelled", None, None, None),
            "1037": ("timeout", None, None, None),
            "999": ("processing", None, None, None),
        }
        for code, (outcome, receipt, amount, phone) in cases.items():
            with self.subTest(result_code=code):
                payload = {"ResultCode": code, "ResultDesc": "desc"}
                if receipt:
                    payload["CallbackMetadata"] = {"Item": [
                        {"Name": "MpesaReceiptNumber", "Value": receipt},
                        {"Name": "Amount", "Value": amount},
                        {"Name": "PhoneNumber", "Value": int(phone)},
                    ]}
                with patch("payment.mpesa.requests.post") as mock_post:
                    mock_post.return_value = fake_response(payload)
                    with patch("payment.mpesa.get_access_token", return_value="tok"):
                        result = mpesa.stk_query(self.payment)
                self.assertEqual(result.outcome, outcome)
                self.assertEqual(result.result_code, code)
                self.assertEqual(result.mpesa_receipt_number, receipt)
                self.assertEqual(result.amount, Decimal(amount) if amount else None)
                self.assertEqual(result.phone_number, phone)
                args, kwargs = mock_post.call_args
                self.assertEqual(args[0], "https://sandbox.safaricom.co.ke/mpesa/stkpushquery/v1/query")
                self.assertEqual(kwargs["json"]["CheckoutRequestID"], "ws_CO_1")

    def test_stk_query_transport_error_raises_query_error(self):
        self.payment.checkout_request_id = "ws_CO_1"
        self.payment.save(update_fields=["checkout_request_id"])
        with patch("payment.mpesa.requests.post", side_effect=requests.ConnectionError("down")):
            with patch("payment.mpesa.get_access_token", return_value="tok"):
                with self.assertRaises(mpesa.MpesaQueryError):
                    mpesa.stk_query(self.payment)
