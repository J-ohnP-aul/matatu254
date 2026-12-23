"""Safaricom Daraja M-Pesa Express client (all HTTP mocked in tests)."""

import base64
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

import requests
from django.conf import settings


class MpesaError(Exception):
    """Base class for Daraja client errors."""


class MpesaAuthError(MpesaError):
    """Credentials missing or OAuth token request failed."""


class MpesaTransportError(MpesaError):
    """HTTP timeout or connection error."""


class MpesaInitiationError(MpesaError):
    """Definite rejection of the STK Push request (no CheckoutRequestID)."""


class MpesaInitiationUnknownError(MpesaError):
    """Indeterminate initiation: request may have been sent."""


class MpesaQueryError(MpesaError):
    """STK Query transport/HTTP failure; payment stays pending."""


_token_lock = threading.Lock()
_cached_token = None
_cached_token_expiry = 0.0


def get_access_token():
    """Return a cached Daraja OAuth token, refreshing 60 s before expiry."""
    global _cached_token, _cached_token_expiry
    now = time.monotonic()
    if _cached_token and now < _cached_token_expiry - 60:
        return _cached_token
    with _token_lock:
        now = time.monotonic()
        if _cached_token and now < _cached_token_expiry - 60:
            return _cached_token
        key = getattr(settings, "MPESA_CONSUMER_KEY", "")
        secret = getattr(settings, "MPESA_CONSUMER_SECRET", "")
        if not key or not secret:
            raise MpesaAuthError("M-Pesa credentials are not configured.")
        auth = base64.b64encode(f"{key}:{secret}".encode()).decode()
        url = f"{getattr(settings, 'MPESA_BASE_URL', '').rstrip('/')}/oauth/v1/generate?grant_type=client_credentials"
        try:
            response = requests.get(
                url, headers={"Authorization": f"Basic {auth}"},
                timeout=getattr(settings, "MPESA_INITIATION_TIMEOUT_SECONDS", 65),
            )
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise MpesaAuthError("M-Pesa authentication failed.") from exc
        token = data.get("access_token")
        if not token:
            raise MpesaAuthError("M-Pesa authentication response had no token.")
        expires_in = int(data.get("expires_in", 3600))
        _cached_token = token
        _cached_token_expiry = time.monotonic() + expires_in
        return _cached_token


@dataclass(frozen=True)
class QueryResult:
    outcome: str  # "success", "cancelled", "timeout", "processing"
    result_code: str
    result_desc: str
    mpesa_receipt_number: str | None = None
    amount: Decimal | None = None
    phone_number: str | None = None


def _timestamp():
    return datetime.now(dt_timezone.utc).strftime("%Y%m%d%H%M%S")


def _password(shortcode, passkey, timestamp):
    return base64.b64encode(f"{shortcode}{passkey}{timestamp}".encode()).decode()


def _base_url():
    return getattr(settings, "MPESA_BASE_URL", "").rstrip("/")


def _timeout():
    return getattr(settings, "MPESA_INITIATION_TIMEOUT_SECONDS", 65)


def stk_push(payment):
    """Send an STK Push for a confirmed draft and return (checkout_id, merchant_id)."""
    shortcode = getattr(settings, "MPESA_SHORTCODE", "")
    passkey = getattr(settings, "MPESA_PASSKEY", "")
    callback_url = getattr(settings, "MPESA_CALLBACK_URL", "")
    if not shortcode or not passkey or not callback_url:
        raise MpesaInitiationError("M-Pesa merchant settings are incomplete.")

    timestamp = _timestamp()
    payload = {
        "BusinessShortCode": shortcode,
        "Password": _password(shortcode, passkey, timestamp),
        "Timestamp": timestamp,
        "TransactionType": getattr(settings, "MPESA_TRANSACTION_TYPE", "CustomerPayBillOnline"),
        "Amount": int(payment.amount),
        "PartyA": payment.phone_number,
        "PartyB": shortcode,
        "PhoneNumber": payment.phone_number,
        "CallBackURL": callback_url,
        "AccountReference": f"MAT-{payment.pk}",
        "TransactionDesc": "Matatu254 fare",
    }
    token = get_access_token()
    url = f"{_base_url()}/mpesa/stkpush/v1/processrequest"
    try:
        response = requests.post(
            url, json=payload,
            headers={"Authorization": f"Bearer {token}"},
            timeout=_timeout(),
        )
        if response.status_code >= 500:
            raise MpesaInitiationUnknownError("M-Pesa gateway returned a server error.")
        response.raise_for_status()
        data = response.json()
    except (requests.Timeout, requests.ConnectionError, MpesaInitiationUnknownError):
        raise MpesaInitiationUnknownError("STK Push outcome is unknown.") from None
    except (requests.RequestException, ValueError) as exc:
        raise MpesaInitiationError("STK Push was rejected.") from exc

    if str(data.get("ResponseCode")) != "0":
        raise MpesaInitiationError(str(data.get("ResponseDescription") or "STK Push rejected."))
    checkout_id = data.get("CheckoutRequestID")
    if not checkout_id:
        raise MpesaInitiationUnknownError("STK Push accepted but returned no CheckoutRequestID.")
    return checkout_id, data.get("MerchantRequestID")


def stk_query(payment):
    """Query Daraja for the terminal (or still-processing) state of a payment."""
    if not payment.checkout_request_id:
        raise MpesaQueryError("Payment has no CheckoutRequestID to query.")
    shortcode = getattr(settings, "MPESA_SHORTCODE", "")
    passkey = getattr(settings, "MPESA_PASSKEY", "")
    if not shortcode or not passkey:
        raise MpesaQueryError("M-Pesa merchant settings are incomplete.")
    timestamp = _timestamp()
    payload = {
        "BusinessShortCode": shortcode,
        "Password": _password(shortcode, passkey, timestamp),
        "Timestamp": timestamp,
        "CheckoutRequestID": payment.checkout_request_id,
    }
    token = get_access_token()
    url = f"{_base_url()}/mpesa/stkpushquery/v1/query"
    try:
        response = requests.post(
            url, json=payload,
            headers={"Authorization": f"Bearer {token}"},
            timeout=_timeout(),
        )
        response.raise_for_status()
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise MpesaQueryError("STK Query failed.") from exc

    code = str(data.get("ResultCode", ""))
    outcomes = {"0": "success", "1032": "cancelled", "1037": "timeout"}
    outcome = outcomes.get(code, "processing")
    metadata = {}
    for item in (data.get("CallbackMetadata") or {}).get("Item") or []:
        if isinstance(item, dict) and "Name" in item:
            metadata[item["Name"]] = item.get("Value")
    amount = metadata.get("Amount")
    phone = metadata.get("PhoneNumber")
    return QueryResult(
        outcome=outcome,
        result_code=code,
        result_desc=str(data.get("ResultDesc") or ""),
        mpesa_receipt_number=metadata.get("MpesaReceiptNumber"),
        amount=Decimal(str(amount)) if amount is not None else None,
        phone_number=str(phone) if phone is not None else None,
    )
