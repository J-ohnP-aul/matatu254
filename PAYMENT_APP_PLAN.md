# Matatu254 — `payment` App (M-Pesa) Design & Implementation Plan

**Status:** Planning draft only — no code, migrations, or branch work implemented yet.
**Target branch:** `mpesa_payment` (to be created from `master` at `4525003`).
**New Django app:** `payment`.
**Goal:** Require passengers to pay via M-Pesa STK Push after choosing a destination stage and before a `JourneySession` is created.

---

## 1. Why this app exists

Today a passenger can scan a matatu QR code, pick any destination stage, and immediately get a tracked journey with arrival alerts — with no fare collection. The `payment` app inserts a single M-Pesa payment step between **stage selection** and **journey creation**, and keeps its own payment/receipt records so passengers can see what they paid.

---

## 2. Verified current system flow (scan → stage → journey)

All paths below are relative to the repo root and reflect the code as of `4525003`.

1. **Scan** — Bottom-nav _Scan_ → `journeys:scan-qr` (`/journeys/scan/`), `journeys/views.py:23` `scan_qr`, `templates/journeys/scan.html`.
   - `static/js/journey-scan.js` uses `BarcodeDetector` on the camera stream or manual code entry (`MAT-0001`).
   - Submits `code_value` via POST to `journeys:scan-result`.
   - If the passenger already has an active journey, a banner warns that scanning another matatu will close it.
2. **Resolve QR → matatu → active trip** — `journeys/views.py:35` `scan_result`:
   - Looks up `fleet.QRCode` where `code_value` matches and `status=ACTIVE` (`fleet/models.py:15`).
   - Gets `qr.matatu`, then `ActiveTrip` where `matatu=...` and `status=ACTIVE` (`trips/models.py`).
   - No match → `messages.error` and redirect back to `journeys:scan-qr`.
   - Match → redirect to `journeys:trip-stages` (`/journeys/trip/<trip_id>/stages/`).
3. **Choose destination stage** — `journeys/views.py:66` `trip_stages`, `templates/journeys/stages.html`:
   - Renders `trip.route.stages.order_by("sequence_order")` as radio buttons (`name="destination_stage_id"`), first stage checked.
   - `static/js/destination-select.js` updates the button text to `Start journey to <stage>` as the selection changes.
   - Form POSTs `destination_stage_id` to `journeys:select-destination`.
4. **Start journey** — `journeys/views.py:73` `select_destination`:
   - Validates `Stage` belongs to `trip.route`.
   - If passenger already has an active journey on the **same** trip → redirect to its tracking page (no new session).
   - If on a **different** trip → `end_journey_service(active_journey)` closes the previous journey immediately.
   - `create_journey_session(request.user, trip, stage)` (`journeys/services.py:31`) creates `JourneySession` with `status=destination_selected`, then redirects to `journeys:journey-detail` (`/journeys/session/<journey_id>/`).
5. **Tracking & notifications** — `journeys/services.py:115` `update_journey_status` runs on GPS pings and the 5s tracking poll: `destination_selected → in_transit → approaching → arrived`. `end_journey` marks a session `ended`.

### What the system already records (answer to "does the system have a record of the journey?")

**Yes.** `journeys/models.py:8` `JourneySession` stores `passenger` (FK `accounts.User`), `trip` (FK `trips.ActiveTrip`), `destination_stage` (FK `r_outes.Stage`), `status`, `start_time`, `end_time`, `completed_stage_ids`, `current_stage_index`. `journeys:history` (`journeys/views.py:278`) lists `ENDED` journeys for the passenger; `templates/accounts/profile.html:31` links to it.

**Important gaps for payment:**

- `JourneySession` has **no boarding/origin stage** — only `trip` + `destination_stage`. If fare depends on where the passenger boarded, we need to capture the origin stage (derived from the vehicle's first/current stage at scan time, or explicitly recorded on the journey/payment).
- `accounts/models.py:17` `User.phone_number` exists (`CharField(max_length=15, unique=True, blank=True, null=True)`), but `accounts/forms.py:26` `CustomUserCreationForm` only collects `username` and `email`, and `accounts/views.py:73` `profile` only edits `profile_image`. So most passengers will have **no phone number on profile** — the payment step must collect and validate one.
- No fare/price data exists in `r_outes`, `fleet`, `trips`, or `core.SystemConfig` (`core/models.py:4`).
- No payment, M-Pesa, or Daraja code/dependency exists anywhere in the repo (`requirements.txt` has `requests`, sufficient for Daraja REST).

---

## 3. Scope of the `payment` app

### In scope (v1)

- **Phone collection & confirmation**: payment form pre-filled from `request.user.phone_number`; passenger can edit/use a different number for this payment; explicit confirmation of the number before sending the STK push. Do not write the payment number to `User.phone_number` in v1.
- **Fare calculation (server-side)**: the origin stage is derived from the active trip's current/nearest confirmed route stage. The server resolves an exact directed `FareRule(origin_stage, destination_stage)`; reverse journeys use a separate rule. Payment is blocked if trip position is unavailable or cannot be matched safely to a route stage.
- **M-Pesa STK Push**: initiate payment via Safaricom Daraja using the confirmed phone number.
- **Payment status tracking**: `draft → pending → success / failed / cancelled / timed_out / paid_pending_journey`, shown to the passenger on a status screen with polling and Daraja callback/query confirmation.
- **Journey gating**: `JourneySession` is created only after successful Daraja verification and an active-trip check. The journey is created atomically once, and only a payment-linked journey may be resumed on the same trip.
- **Payment records**: persistent `Payment` rows tied to passenger, trip, origin/destination stages, amount, phone used, M-Pesa identifiers, and resulting `JourneySession`. A separate `PaymentEvent` table and callback-secret digest are not required in v1.
- **Receipt & history**: receipt view and passenger-visible payment history, plus a link from the profile/tracking pages. A missing receipt number is a reconciliation detail, not a reason to reject verified success.
- **Admin visibility**: read-only payment list/detail in Django admin for reconciliation, including `paid_pending_journey` and initiation failures.

### Out of scope (v1)

- Refunds, partial payments, split fares, coupons, wallets, or M-Pesa PayBill/Till manual reconciliation.
- Conductor-side cash collection or conductor approval of payments.
- Auto-renewing/subscriptions, multi-passenger family payments.
- Changing existing `journeys` tracking/notifications behaviour beyond the gating hook.

---

## 4. Target user flow (pay → ride)

```mermaid
flowchart TD
    A[Scan QR / enter code] --> B[scan_result: resolve ACTIVE QR + ACTIVE trip]
    B --> C[trip_stages: pick destination stage]
    C --> D[POST select_destination]
    D --> E[payment: phone form prefilled from User.phone_number, editable]
    E --> F[Confirm M-Pesa number]
    F --> G[payment: server resolves origin/destination FareRule and initiates STK Push]
    G --> H[Status screen: pending, awaiting callback/query]
    H -->|Verified callback/query success| I[Mark payment SUCCESS]
    H -->|Verified failed/cancelled/timeout| J[Mark terminal state]
    I --> K[Create one JourneySession + close prior journey atomically]

3. **Phone step**: form shows `User.phone_number` prefilled when available; the passenger may use or edit a M-Pesa number, but v1 does not write an alternate number back to `User.phone_number`. Validate and normalize Kenyan M-Pesa format, show the normalized number, and require explicit confirmation before STK Push.

5. **Status screen**: passenger sees "Check your phone for the M-Pesa prompt" with live status from `/payment/status/<payment_id>/json/`. Show amount, origin, destination, and the phone number used. Drafts do not appear in pending status because no STK Push was sent.

- **Phase 2 — Fare & phone handling**: implement server-derived origin stage, exact directed FareRule lookup, normalization, and draft creation after confirmation.
```

Step-by-step:

1. Passenger scans QR (or types code) → `scan_result` → `trip_stages` (unchanged).
2. Passenger picks a destination stage and submits. Instead of creating a journey, the request enters the `payment` app (see §6.3 for the integration hook).
3. **Phone step**: form shows `User.phone_number` prefilled when available; the passenger may use or edit a M-Pesa number, but v1 does not write an alternate number back to `User.phone_number`. Validate and normalize Kenyan M-Pesa format, show the normalized number, and require explicit confirmation before STK Push.
4. **STK push**: after confirmation, create or reuse a `draft` with the immutable origin/destination/fare snapshot and normalized phone. Initiate Daraja STK Push; only a response with a CheckoutRequestID transitions it to `pending` and stores the supplier identifiers.
5. **Status screen**: passenger sees "Check your phone for the M-Pesa prompt" with live status from `/payment/status/<payment_id>/json/`. Show amount, origin, destination, and the phone number used. Drafts do not appear in pending status because no STK Push was sent.
6. **Success**: a Daraja callback or STK Query result independently confirms the payment and matches the stored phone, amount, trip, destination, and IDs. Only then mark `success` and atomically create the `JourneySession` (closing any previous active journey at this point, not before). Redirect to `journeys:journey-detail`.
7. **Failure / cancel / timeout**: mark status accordingly, display a clear message, and offer **"Start again"** → back to stage selection (or retry phone entry) with **no `JourneySession` created**.
8. **Receipts**: after success, show a receipt page and add links in payment history and on the tracking page/profile.

---

## 5. Payment status state machine

| Status                 | Meaning                                                                                   | Terminal?                | UX                                                      |
| ---------------------- | ----------------------------------------------------------------------------------------- | ------------------------ | ------------------------------------------------------- |
| `draft`                | Origin/destination/phone/fare are confirmed, but STK Push has not been sent               | No                       | Review and confirm before initiation                    |
| `pending`              | STK Push accepted and awaiting callback/query confirmation                                | No                       | "Enter your M-Pesa PIN on your phone" + spinner/polling |
| `success`              | Verified callback or STK Query confirms success                                           | Yes                      | Create exactly one journey, show receipt                |
| `failed`               | Daraja reports a terminal non-success result                                              | Yes                      | Reason + "Start again"                                  |
| `cancelled`            | Passenger cancels the STK prompt (`ResultCode == 1032`)                                   | Yes                      | "Payment cancelled" + "Start again"                     |
| `timed_out`            | No terminal result after STK Query and the 3-minute reconciliation window                 | Yes                      | "Payment timed out" + "Start again"                     |
| `paid_pending_journey` | Daraja success is verified, but the trip is no longer eligible or journey creation failed | No, reconciliation state | Keep payment visible for admin reconciliation           |

Rules:

- Create a `draft` after server-side validation of trip, origin stage, destination stage, phone, and exact directed fare. `pending` means the STK initiation response established a CheckoutRequestID.
- Initiation HTTP/transport failure with no CheckoutRequestID must not remain `pending`; mark `failed` or `initiation_unknown` and offer retry. `initiation_unknown` has no CheckoutRequestID and cannot be resolved by STK Query.
- Callbacks are idempotent under `transaction.atomic()` and `select_for_update()`. A success transition creates at most one journey through the `Payment.journey` OneToOne link.
- Never move a late success to `timed_out` before STK Query; never let a local timeout discard proven success.
- Query pending attempts through `/payment/status/<payment_id>/json/` and a scheduled reconciliation command. STK Query requires `CheckoutRequestID`; records with no identifier cannot be queried.
- Only one active `draft`/`pending` attempt may exist per passenger. Django 5.2 on SQLite supports conditional `UniqueConstraint`; the application must additionally guard with a transaction and retry path because SQLite has no PostgreSQL-style `select_for_update()` row locking.
- Successful callback/query evidence must match the stored passenger, trip, destination, normalized phone, amount, and Checkout/Merchant identifiers. Callback shortcode verification is not required because the callback response does not expose a shortcode in a documented, consistent field.

---

## 6. Design

### 6.1 Fare model

- V1 uses a stage-to-stage fare, not a flat fare.
- The origin stage is the active trip's current/nearest stage confirmed against the trip route and valid GPS position. If position is missing or matching is unsafe, stop payment and show an origin unavailable error.
- `FareRule` is admin-managed and stores the directed pair: `origin_stage`, `destination_stage`, `amount`, `active`, and timestamps.
- Fares are exact directed pairs. A→B and B→A are separate rules and do not share automatically.
- `Payment.amount` is copied server-side when the attempt becomes `draft`. The fare is never accepted from request data. Store `FareRule` as a FK or snapshot the rule ID/amount so fare changes cannot alter an existing attempt.
- The fare view and draft creation use `transaction.atomic()` and verify that both stages belong to `trip.route`.

### 6.2 Proposed model (`payment/models.py`)

```text
Payment
  passenger          FK accounts.User (related_name="payments")
  trip               FK trips.ActiveTrip
  origin_stage       FK r_outes.Stage
  destination_stage  FK r_outes.Stage
  fare_rule          FK payment.FareRule (PROTECT)
  amount             DecimalField(max_digits=10, decimal_places=2)
  phone_number       CharField(max_length=15)
  status             CharField(choices=draft/pending/success/failed/cancelled/timed_out/paid_pending_journey)
  checkout_request_id CharField(max_length=64, blank=True, null=True, unique=True)
  merchant_request_id CharField(max_length=64, blank=True, null=True, unique=True)
  mpesa_receipt_number CharField(max_length=64, blank=True, null=True)
  result_code        CharField(max_length=16, blank=True)
  result_desc        TextField(blank=True)
  journey            OneToOneField(journeys.JourneySession, null=True, blank=True,
                                   on_delete=SET_NULL, related_name="payment")
  expires_at         DateTimeField(null=True, blank=True)
  initiated_at       DateTimeField(null=True, blank=True)
  completed_at       DateTimeField(null=True, blank=True)
  created_at         DateTimeField(auto_now_add=True)
  updated_at         DateTimeField(auto_now=True)

FareRule
  origin_stage       FK r_outes.Stage
  destination_stage  FK r_outes.Stage
  amount             DecimalField(max_digits=10, decimal_places=2)
  active             BooleanField(default=True)
  created_at         DateTimeField(auto_now_add=True)
  updated_at         DateTimeField(auto_now=True)

Constraints:
- UniqueConstraint(origin_stage, destination_stage) on active FareRule values.
- Conditional UniqueConstraint(passenger, condition=Q(status__in=["draft", "pending"]))
  to enforce one active attempt where supported by the production database.
- UniqueCheckoutRequestID and UniqueMerchantRequestID when present.
- Journey remains unique through OneToOneField.
```

A separate `PaymentEvent` table and callback-secret digest are optional follow-up work, not v1 requirements. Minimal Payment fields retain initiation, callback/query result, identifiers, amount, timestamps, and receipt for reconciliation.

### 6.3 Integration points in existing code

| File                                                                   | Change                                                                                                                                                                                                         |
| ---------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `journeys/views.py:73` `select_destination`                            | On POST, validate destination stage and trip; derive origin stage from server-tracked trip position; resolve the directed fare; and create a `draft` PaymentAttempt instead of creating a journey immediately. |
| `journeys/views.py:87` old-journey close                               | Move old-journey closure into the successful payment transaction. Do not close it for a draft, failed, cancelled, timeout, or paid_pending_journey state.                                                      |
| `config/settings.py`                                                   | Add `'payment'` to `INSTALLED_APPS`; add Daraja environment settings and the 3-minute pending window. No secrets are committed.                                                                                |
| `config/urls.py`                                                       | Add `path('payment/', include('payment.urls'))` with `app_name = "payment"`.                                                                                                                                   |
| `templates/journeys/stages.html`                                       | Change the confirm copy to "Continue to payment" and display no client-computed fare.                                                                                                                          |
| `static/js/destination-select.js`                                      | Update selection/button copy only; it may not calculate or submit a fare.                                                                                                                                      |
| `accounts/forms.py` / `templates/accounts/profile.html`                | Do not add profile phone saving in v1. The payment form is the only phone-entry surface.                                                                                                                       |
| `templates/journeys/tracking.html` / `templates/accounts/profile.html` | Add View receipt and Payment history links.                                                                                                                                                                    |
| `sw.js`                                                                | Add no-store bypass behavior for `/payment/` pages/JSON and bump `CACHE_NAME` for static asset changes.                                                                                                        |

### 6.4 Daraja / M-Pesa service design (`payment/services.py`, `payment/mpesa.py`)

- **Auth**: OAuth token from the sandbox or production base URL, cached with expiry and deduplicated refresh.
- **STK Push**: use PayBill `TransactionType=CustomerPayBillOnline`, configured shortcode as `BusinessShortCode`, and the configured passkey/credentials. Confirm official Amount serialization and PartyB behavior in sandbox before implementation; never send a float or client amount.
- **Draft confirmation**: normalize and confirm the passenger phone, but do not create `pending` until the STK Push request is sent and a CheckoutRequestID is received.
- **Callback**: `@csrf_exempt + @require_POST` at `/payment/callback/`; parse bounded JSON, match both checkout and merchant identifiers, verify stored amount/phone/route snapshot, and call STK Query before final success. Return Daraja's accepted response promptly. Do not claim shortcode verification unless the official callback payload and tests prove that field is present and reliable.
- **STK Query**: only call for rows with a CheckoutRequestID. Terminal success/failure/cancellation and receipt availability come from the supplier response. Records with no identifier remain `failed` or `initiation_unknown`; they are not queryable.
- **Late success**: callback/query success may override `draft`, `pending`, or `timed_out` only when supplier evidence is consistent and no journey is already linked. It must not create a second journey.
- **Public callback URL**: HTTPS callback URL is required. A public callback may include a secret application path segment as an extra defense, but Daraja callback matching and STK Query remain mandatory. A callback signature/HMAC is not assumed because Safaricom callback signing is not established for this integration.
- **Reconciliation**: run a management command for stale pending and initiation-unknown records. It may only mark timed_out after STK Query has no terminal success and the 3-minute window is exhausted.

### 6.5 URLs, views, templates (proposed)

| URL                                      | View                  | Purpose                                                               |
| ---------------------------------------- | --------------------- | --------------------------------------------------------------------- |
| `/payment/start/<int:payment_id>/`       | `payment_start`       | Confirm phone and show server-computed amount for an existing `draft` |
| `/payment/status/<int:payment_id>/`      | `payment_status`      | Live status screen                                                    |
| `/payment/status/<int:payment_id>/json/` | `payment_status_json` | Owner-only JSON; stale pending rows may trigger one STK Query         |
| `/payment/callback/`                     | `mpesa_callback`      | Daraja STK callback                                                   |
| `/payment/receipt/<int:payment_id>/`     | `payment_receipt`     | Owner-only receipt                                                    |
| `/payment/history/`                      | `payment_history`     | Passenger payment history                                             |

Polling uses only `/payment/status/<payment_id>/json/`. The response is limited to status, result description, journey ID, amount, and receipt fields; it contains no callback payload or secrets.

### 6.6 Security & reliability rules

- Amount, fare rule, trip, origin/destination stages, and phone are server-controlled.
- Callback success requires matching Checkout/Merchant identifiers and consistent amount/phone; STK Query independently confirms success before journey creation. Callback ID alone is insufficient.
- Lock the `Payment` row and use `transaction.atomic()` around supplier-state transition plus journey creation. On SQLite, treat `select_for_update()` as no-op for this database and rely on conditional uniqueness plus the one-linked-OneToOne invariant and deterministic retry.
- All passenger views use `@login_required` and filter `passenger=request.user`. Callback parsing is bounded and logs only redacted fields.
- Payment/status/receipt responses use `Cache-Control: no-store`, and `/payment/` bypasses cache-first PWA handling.
- STK HTTP/transport failures have typed handling; `pending` is not set when no CheckoutRequestID exists.
- Never save an alternate phone number to `User.phone_number` in v1.
- FK rules keep payment records protected from deleting fare/trip/stage/passenger data; the `journey` link uses `SET_NULL` for journey cleanup.

## 8. Open decisions to settle before coding

1. **Origin matching**: confirmed option — use active trip current/nearest stage, require safe GPS/route match, and block payment otherwise.
2. **Fare administration**: confirmed option — admin-managed exact directed FareRule pairs.
3. **Fare missing rule**: block payment and show an admin configuration error until an active exact origin/destination rule exists.
4. **Merchant account**: PayBill v1 — use `CustomerPayBillOnline`; confirm official sandbox fields, Amount serialization, and PartyB before payload implementation.
5. **Existing journey**: same-trip resume only for an active JourneySession linked to a successful payment. Switching matatus closes the old journey only after a successful new payment.
6. **Retry**: block retry while a passenger has a `draft`/`pending` attempt; history remains separate and terminal attempts can start a new attempt.
7. **Profile phone**: no profile saving in v1.
8. **Receipt**: optional; successful supplier verification creates the journey even if a receipt number is absent.
9. **Database**: use SQLite-compatible conditional uniqueness and transaction/OneToOne invariants. Verify that production also uses SQLite before release; if moved to PostgreSQL, partial constraints and row locking become stronger.
10. **Callback secret/signature**: use the existing HTTPS callback URL without assuming an HMAC; optional secret callback path must not replace ID and STK Query validation.
