from django.test import SimpleTestCase, override_settings

from payment.mpesa import (
    MpesaAuthError,
    MpesaError,
    MpesaInitiationError,
    MpesaInitiationUnknownError,
    MpesaQueryError,
    get_access_token,
)


class MpesaConfigAndErrorsTests(SimpleTestCase):
    def test_missing_credentials_raise_auth_error_without_http(self):
        with override_settings(MPESA_CONSUMER_KEY="", MPESA_CONSUMER_SECRET=""):
            with self.assertRaises(MpesaAuthError):
                get_access_token()

    def test_typed_errors_distinguish_definite_rejection_from_unknown(self):
        for error_cls in (
            MpesaAuthError,
            MpesaInitiationError,
            MpesaInitiationUnknownError,
            MpesaQueryError,
        ):
            with self.subTest(error=error_cls.__name__):
                self.assertTrue(issubclass(error_cls, MpesaError))
        self.assertFalse(issubclass(MpesaInitiationUnknownError, MpesaInitiationError))
