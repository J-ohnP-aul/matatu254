# Payment App Plan Review

**Reviewed:** 2026-12-23
**Baseline:** commit `4525003f6598dd6027837817c19f015043c914e5`
**Verdict:** **READY** — the major lifecycle, fare, callback, database, and journey-gating choices are now resolved below. Remaining Daraja payload details require sandbox verification during implementation.

## Scope and verification notes

- Read sections 2 and 6.3 of `PAYMENT_APP_PLAN.md`, the cited source files, repository tests, deployment configuration, and official Safaricom page links.
- The official Daraja documentation pages could not be extracted in this environment. No Daraja behavior is guessed below; items marked **UNVERIFIED** require official confirmation.
- Master is unchanged: `git rev-parse master` equals `4525003f659...` and it is an ancestor of itself. The plan's baseline claim is correct.
- `python manage.py test journeys --verbosity 1` is not green at the baseline: two unauthenticated scan tests are redirected to login, and an existing active-journey banner test expects text that has changed. This baseline damage must be corrected or accounted for before payment work.

## PART 1 — Fact check

| Claim                                                                                | Status                               | Evidence                                                                                                                                |
| ------------------------------------------------------------------------------------ | ------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------- |
| Bottom nav Scan uses `journeys:scan-qr` at `/journeys/scan/`                         | CONFIRMED                            | `journeys/urls.py:7`, `journeys/views.py:23-26`                                                                                         |
| `scan_qr` renders `templates/journeys/scan.html`                                     | CONFIRMED                            | `journeys/views.py:27`                                                                                                                  |
| Manual/Barcode scanning submits `code_value` to `journeys:scan-result`               | CONFIRMED                            | `templates/journeys/scan.html:31-33` and `static/js/journey-scan.js:...` (manual and detector submit the form); `journeys/urls.py:8`    |
| Scanner warns when another matatu is scanned                                         | CONFIRMED                            | `templates/journeys/scan.html` and `journeys/views.py:23-28`; current text says active trip and that switching closes it                |
| `scan_result` matches active `QRCode`, then active `ActiveTrip`                      | CONFIRMED                            | `journeys/views.py:35-59`                                                                                                               |
| No match redirects to `journeys:scan-qr`                                             | CONFIRMED for app-logged-in requests | `journeys/views.py:35-64`; the view itself is `@login_required(login_url="accounts:register")`, so anonymous requests go to login first |
| Match redirects to `journeys:trip-stages`                                            | CONFIRMED                            | `journeys/views.py:60-64`                                                                                                               |
| `trip_stages` displays ordered route stages and a radio named `destination_stage_id` | CONFIRMED                            | `journeys/views.py:66-69`; `templates/journeys/stages.html:34-44`                                                                       |
| `destination-select.js` updates button text                                          | CONFIRMED                            | `static/js/destination-select.js:17-22`                                                                                                 |
| `select_destination` validates stage belongs to trip route                           | CONFIRMED                            | `journeys/views.py:73-77`                                                                                                               |
| Same-trip active journey resumes and no session is created                           | CONFIRMED                            | `journeys/views.py:80-84`                                                                                                               |
| Different-trip active journey is closed before a new session is created              | CONFIRMED                            | `journeys/views.py:86-94`                                                                                                               |
| `create_journey_session` creates `destination_selected`                              | CONFIRMED                            | `journeys/services.py:31-37`; model default remains `initiated`, but the explicit service sets `destination_selected`                   |
| New journey redirects to `/journeys/session/<id>/`                                   | CONFIRMED                            | `journeys/views.py:96-96`; route `journeys/urls.py:10`                                                                                  |
| Tracking/status transitions run in GPS pings and 5-second polling                    | CONFIRMED                            | `trips/services.py:58-62, 69-79`; `journeys/views.py:103-104,139-140`                                                                   |
| `update_journey_status` progresses through the named states                          | CONFIRMED                            | `journeys/services.py:115-158`                                                                                                          |
| `JourneySession` fields match the plan                                               | CONFIRMED                            | `journeys/models.py:8-35`                                                                                                               |
| `journeys:history` lists ENDED journeys                                              | CONFIRMED                            | `journeys/views.py:278-282`                                                                                                             |
| Profile links to journey history                                                     | CONFIRMED                            | `templates/accounts/profile.html:31` (selection already supplied in the plan)                                                           |
| Journey has no boarding/origin stage                                                 | CONFIRMED                            | `journeys/models.py:23-24` has trip and destination only                                                                                |
| `User.phone_number` is unique nullable blank                                         | CONFIRMED                            | `accounts/models.py:17`                                                                                                                 |
| Registration collects only username and email                                        | CONFIRMED                            | `accounts/forms.py:26-29`                                                                                                               |
| Profile only edits `profile_image`                                                   | CONFIRMED                            | `accounts/views.py:73-85`; it uses `ProfileImageForm` at `accounts/forms.py:6-20`                                                       |
| No fare/price model exists in route/fleet/trip/core                                  | CONFIRMED                            | `r_outes/models.py`, `fleet/models.py`, `trips/models.py`, `core/models.py:4-12`; no fare fields found                                  |
| No payment code/dependency exists; `requests` is present                             | CONFIRMED                            | No `payment/` app; `requirements.txt:6` lists `requests>=2.31,<3.0`                                                                     |
| `static/js/destination-select.js` should update copy                                 | CONFIRMED                            | `static/js/destination-select.js:17-22`                                                                                                 |
| `config/settings.py` should add payment app                                          | CONFIRMED if the app is created      | Payment app is absent and not in `INSTALLED_APPS` (`config/settings.py:90-106`)                                                         |
| `config/settings.py` already loads `.env` and has public-host settings               | CONFIRMED                            | `config/settings.py:11-14, 27-29, 44-70`                                                                                                |
| `sw.js` convention is cache static assets and bump `CACHE_NAME`                      | CONFIRMED                            | `sw.js:1-101`; navigation responses are network-first/fresh                                                                             |

### 6.3 integration-point fact check

| Plan row                                            | Status                                              | Evidence / correction                                                                                                     |
| --------------------------------------------------- | --------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| `journeys/views.py:73` `select_destination` handoff | CONFIRMED location                                  | The POST currently creates the journey directly at `journeys/views.py:73-96`; no payment app exists                       |
| Move old journey close after success                | CONFIRMED needed, and differs from current behavior | Current close is `journeys/views.py:86-91` before `create_journey_session`                                                |
| `config/settings.py` app/settings                   | CONFIRMED location                                  | app registration is `INSTALLED_APPS:90-106`                                                                               |
| `config/urls.py` include payment                    | CONFIRMED location                                  | root include patterns are `config/urls.py:38-49`                                                                          |
| stages template button copy                         | CONFIRMED location                                  | `templates/journeys/stages.html:44`                                                                                       |
| destination JS copy                                 | CONFIRMED location                                  | `static/js/destination-select.js:17-22`                                                                                   |
| profile phone editing optional                      | CONFIRMED gap                                       | Registration and profile currently do not edit phone; management does edit conductor phone at `management/forms.py:63-74` |
| tracking/profile links                              | CONFIRMED location                                  | Tracking and profile templates are appropriate but no payment routes yet                                                  |
| `sw.js` bump                                        | CONFIRMED convention                                | `sw.js:1,8,34,92-99`                                                                                                      |

## PART 2 — Suspected flaws

| ID   | Severity    | Evidence                                                                                                                                                                                                                                                                                                                             | Impact                                                                                                                                                                 | Recommended change                                                                                                                                                                                                                                                                                                                          | Confidence |
| ---- | ----------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------- |
| F-01 | **Blocker** | Plan §5 makes timeout terminal and callbacks only mutate the first terminal state. Proposed callback still is the success producer. A callback after timeout is ignored.                                                                                                                                                             | A passenger is charged but no journey is created: the precise paid-but-no-journey loss.                                                                                | Never mark a payment terminal solely from wall-clock expiry before querying Daraja. Status must be `pending`/`query_pending` until STK Query confirms success, failure, cancellation, or an official terminal state. If success is learned late, create exactly one journey and override only a non-success timeout state.                  | HIGH       |
| F-02 | **Blocker** | Trip can be completed by `trips/services.py:complete_trip`; active journey can be ended. The plan has no payment state for success with no journey and no trip/destination validation on success.                                                                                                                                    | Passenger pays, trip ends, destination is passed, or callback arrives after no longer eligible; money is captured but ride cannot be started.                          | Add `paid_pending_journey` and/or `journey_failed` state. On success atomically verify passenger/trip/route/destination are still valid and trip is active. Keep a reconciliation queue/refund-required state if no journey can be created; never silently discard the payment.                                                             | HIGH       |
| F-03 | **Blocker** | `CheckoutRequestID` is not proposed as `unique`; callback is public; no amount/phone/shortcode/merchant validation or secret callback token is specified.                                                                                                                                                                            | Any replay or guessed/duplicated CheckoutRequestID could mutate or create journeys.                                                                                    | Store `checkout_request_id` and `merchant_request_id` unique where supplied; bind callback to both payment attempt and merchant; require HMAC/token if an official gateway mechanism is available, otherwise secret callback URL plus independent STK Query. Enforce passenger, trip, destination, normalized phone, shortcode, and amount. | HIGH       |
| F-04 | **Blocker** | `select_destination` POST supplies `destination_stage_id` only to a redirect, but `/payment/start/<trip_id>/` has no destination parameter in the proposed URL.                                                                                                                                                                      | Destination choice is dropped or can be changed; payment and journey can disagree.                                                                                     | Add a server-created `PaymentAttempt` or include signed payment attempt ID in the start URL. Carry `trip_id + destination_stage_id + passenger_id + fare snapshot` in an immutable pending row before leaving journey selection.                                                                                                            | HIGH       |
| F-05 | **Blocker** | No database constraint is proposed for one pending payment. Local DB defaults to SQLite (`config/settings.py:185-196`); Render provisions a PostgreSQL service in `render.yaml:27-31`, but the app must receive a matching `DATABASE_URL`. `select_for_update()` has no effect in SQLite and only locks returned rows on PostgreSQL. | Concurrent starts can create two pending payments; a passenger can retry/submit multiple STK pushes.                                                                   | Add a partial unique constraint `UNIQUE(passenger) WHERE status='pending'` on PostgreSQL (or a portable active_attempt OneToOne plus indexes), and recheck inside an atomic transaction. If SQLite production is intended, document it and implement an application lock too; Render should explicitly verify PostgreSQL.                   | HIGH       |
| F-06 | **High**    | The proposed flow creates `pending` before calling Daraja but has no required CheckoutRequestID/merchant ID on initiation failure.                                                                                                                                                                                                   | STK HTTP errors, timeout, DNS, and invalid credentials leave permanent pending rows with no way to reconcile.                                                          | Make initiation return a typed result. Store initiation request/event and error. If no CheckoutRequestID is returned, transition to `failed` or `cancelled` immediately with a retry-safe reason; retain one reconciliation attempt for unverified supplier responses.                                                                      | HIGH       |
| F-07 | **High**    | §6.4 says status polling `/payment/<id>/status/`; §6.5 gives `/payment/status/<id>/` and `/payment/status/<id>/json/`.                                                                                                                                                                                                               | Broken routes/polling and implementation ambiguity.                                                                                                                    | Adopt `/payment/status/<int:payment_id>/` and `/payment/status/<int:payment_id>/json/` as the only routes. Remove `/payment/<id>/status/` and describe one canonical status JSON.                                                                                                                                                           | HIGH       |
| F-08 | **High**    | `Payment.amount` is Decimal, but STK payload currently specifies `Amount` without an explicit serialization rule.                                                                                                                                                                                                                    | A Decimal string or two-decimal float may be rejected or rounded inconsistently.                                                                                       | Mark **UNVERIFIED** until official Safaricom confirms accepted JSON amount type/precision. Until then, compute a safe integer minor unit or whole-KES policy in code and tests, validate M-Pesa's exact requirement, and never pass float; define Daraja 2-decimal behavior in an adapter.                                                  | HIGH       |
| F-09 | **High**    | STK Query is proposed as a fallback, but the plan's success design only names callback metadata as the source of `mpesa_receipt_number`.                                                                                                                                                                                             | A successful query may have no receipt number available; success may be under-recorded or rejected.                                                                    | Store receipt as nullable. Define success from verified ResultCode/status fields and record receipt only when present. A separate reconciliation field may be needed for later callback/statement receipt retrieval.                                                                                                                        | HIGH       |
| F-10 | **High**    | §6.4 hardcodes `CustomerPayBillOnline` and `PartyB` but PayBill and Till use potentially different Daraja values.                                                                                                                                                                                                                    | Production STK Push payload will fail or be routed to the wrong merchant.                                                                                              | Mark **UNVERIFIED** until official type names and PartyB rules are confirmed. Store `transaction_type` and party configuration in settings. Implement separate PayBill/Till payload adapters and tests.                                                                                                                                     | HIGH       |
| F-11 | **Medium**  | `sw.js` caches only static assets and network-fetched navigation HTML; JSON `/payment/status/.../json/` and status HTML are not matched by cache rules.                                                                                                                                                                              | Status screen remains fresh; no current evidence of sensitive payment page caching, but future cache rules or navigation fallback could expose stale/redirected pages. | Explicitly leave `/payment/` out of cache-first rules and list it in an offline bypass. Set `Cache-Control: no-store` on payment/status/receipt views and JSON; do not cache callbacks or sensitive HTML.                                                                                                                                   | MEDIUM     |
| F-12 | **High**    | Saving an editable, unverified number to `User.phone_number` can overwrite or claim a number in the unique field. The plan only mentions uniqueness.                                                                                                                                                                                 | Two users cannot share the number, and a malicious or mistaken entry can steal the profile identity or block another account.                                          | Do not save the payment number directly. Save only after successful Daraja verification tied to that payment and the same passenger, use a transaction for profile update, recheck unique ownership, and let the user confirm. Consider a separate verified-phone table instead of making profile phone inherently verified.                | HIGH       |
| F-13 | **High**    | Proposed FKs are likely `CASCADE` for passenger/trip/stage and `OneToOne` for journey. Existing journey/trip/stage deletes are cascading.                                                                                                                                                                                            | Deleting a trip, stage, passenger, or journey can destroy audit/reconciliation records or make paid records disappear.                                                 | Use `PROTECT` for passenger/trip/stage/route? at minimum for successful reconciliable payments, and `SET_NULL` for journey link. Keep append-only event/audit rows. Retain legal payment history independently of journey deletion.                                                                                                         | HIGH       |
| F-14 | **Medium**  | No management command exists and no scheduler/Cron/Beat configuration exists in `render.yaml` or settings.                                                                                                                                                                                                                           | Pending payments never become expired and callback/STK Query fallback is not operationalized.                                                                          | Add an explicit command, migration/schedule settings, and idempotency; on Render use a job/cron or a background worker documented in `render.yaml`. Add metrics/logging and a retry schedule.                                                                                                                                               | MEDIUM     |

## Additional findings

| ID   | Severity    | Evidence                                                                                                                                                                                                             | Impact                                                                                                                                                                                        | Recommended change                                                                                                                                                                                                                                | Confidence |
| ---- | ----------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------- |
| A-01 | **Blocker** | `select_destination` currently resumes an active journey on the same trip before any payment hook. The plan says preserving this is an existing behavior but also says JourneySession is only created after success. | A passenger could create or resume a journey without a new successful payment if state is not explicitly tied to a Payment, or a stale paid journey could be misclassified.                   | Resume only a journey with a successful `Payment` link for that passenger/trip/destination. The new payment route must distinguish a genuine already-paid/resume case from a pre-payment active journey.                                          | HIGH       |
| A-02 | **High**    | Existing `select_destination` has no transaction/row locking; active journey lookup and old journey close/create are separate operations.                                                                            | Concurrent POSTs or callback/poll races can leave duplicate journeys or close a new journey.                                                                                                  | Use `transaction.atomic()` and lock passenger, active journey, and payment/attempt rows in a deterministic order. Add unique active/passenger constraints or one in-flight attempt invariant.                                                     | HIGH       |
| A-03 | **High**    | `complete_trip` in `trips/services.py:99+` marks trip complete and closes open journeys. The plan's success callback does not validate trip status.                                                                  | Callback success after completion may create a tracking session for an inactive trip.                                                                                                         | Reject or reconcile success unless trip is still eligible; do not mark it ordinary failure because it may have been charged.                                                                                                                      | HIGH       |
| A-04 | **High**    | STK callback and status polling are public unauthenticated/owner pathways. The plan gives callback no replay metadata or signed/verified gateway mechanism.                                                          | Callback forgery, replay, enumeration, and payment status spoofing.                                                                                                                           | Callback allowlists; validate random secret/token and Checkout/Merchant IDs; verify with STK Query; rate-limit; never trust `ResultCode` alone; bind status view to owner and return minimal fields.                                              | HIGH       |
| A-05 | **Medium**  | The journey suite has duplicate and outdated tests; baseline run found unauthenticated scan tests and stale text assertions.                                                                                         | Payment changes may appear green while existing behavior remains broken or tests are not exercising the intended logged-in flow.                                                              | Establish a clean baseline first: add login setup to scan tests, update stale active-banner assertion, and characterize same-trip/different-trip switch behavior before changing it.                                                              | HIGH       |
| A-06 | **Medium**  | A paid success callback will create notifications and tracking changes; `update_journey_status` and notification functions already react to GPS immediately.                                                         | If success creates a journey while GPS is already past destination, status/notifications may jump to arrived/approach immediately, and notifications may duplicate across poll/ping/callback. | Create journey and payment link atomically, then re-run normal status update once under locks. Preserve existing dedup and test callback + ping + poll concurrency; do not send a success notification in the callback if journey creation fails. | MEDIUM     |
| A-07 | **Medium**  | `JourneySession` and `Payment` propose a OneToOne but no Partial unique constraint for exactly one journey per payment.                                                                                              | Without an additional unique link enforced by the DB, a replay or concurrent callback can create duplicate journey sessions.                                                                  | Use `Payment.journey = OneToOneField`; keep the callback's journey creation in the same transaction after locking the payment. A separate immutable success event prevents replay side effects.                                                   | HIGH       |
| A-08 | **Medium**  | The plan proposes storing raw callback metadata and a receipt, but no append-only event or reconciliation schema.                                                                                                    | Amount/receipt disputes and failures are hard to diagnose.                                                                                                                                    | Add append-only `PaymentEvent` records for initiation, callback, query, timeout, journey creation, and reconciliation, with timestamps and redacted payload/digest.                                                                               | HIGH       |

## Exact replacement text

### §3 — Journey gating, status, and paid/no-journey

Replace the `Journey gating` and `Status tracking` bullets with:

```text
- Journey gating: a JourneySession is created once and only once inside the same
  atomic transaction that records verified Daraja success and binds the payment to
  the journey. Journey creation requires an active trip, a destination stage on
  that trip route, and the passenger's payment attempt. Existing same-trip journeys
  are resumed only if linked to a successful payment; failed/timeout payment never
  closes or resumes another journey.
- Payment status tracking: pending -> success / failed / cancelled / timed_out /
  paid_pending_journey. Wall-clock expiry is not success evidence and must not
  close reconciliation. STK Query decides terminal supplier outcome. Any success
  that cannot create a journey is retained as paid_pending_journey and escalated
  for reconciliation/refund handling; it is never silently dropped.
```

### §5 — State machine replacement

Replace the status table/rules with:

```text
| Status | Meaning | Terminal? | Journey allowed? |
|---|---|---|---|
| pending | STK Push initiated and awaiting callback/query | No | No |
| success | Daraja callback or STK Query independently confirms success | Yes | Yes, under transaction |
| failed | Daraja reports a non-success terminal failure | Yes | No |
| cancelled | Passenger cancels or Daraja reports cancellation | Yes | No |
| timed_out | STK Query reports expiry/timeout, or reconciliation window passes after query exhaustion | Yes | No unless later verified success |
| paid_pending_journey | Verified paid, but journey creation is blocked by trip/destination/race | No for reconciliation | No until corrected/replayed safely |

Rules:
- Create all pending rows with passenger, trip, destination stage, fare snapshot,
  and normalized phone before initiation.
- Only initiation success may store CheckoutRequestID/MerchantRequestID.
- An initiation HTTP error or timeout has no CheckoutRequestID and transitions
  pending -> failed unless the response is indeterminate; indeterminate attempts
  use a dedicated reconciliation state and are queried safely.
- Callback and STK Query may update supplier evidence, but only a successful
  verified transition under select_for_update may create the journey.
- The first genuinely successful terminal transition wins; never allow an ordinary
  timed_out state to discard a later proven success.
- Add a database uniqueness rule for one active pending attempt per passenger and
  a unique Payment -> Journey OneToOne link.
- Resume an existing same-trip journey only if it is linked to a successful payment.
```

### §6.2 — Model replacement

Replace the proposed model block with:

```text
PaymentAttempt
  passenger          FK accounts.User (PROTECT, related_name="payments")
  trip               FK trips.ActiveTrip (PROTECT)
  origin_stage       FK r_outes.Stage (nullable, PROTECT), only if fare decision requires it
  destination_stage  FK r_outes.Stage (PROTECT)
  amount             DecimalField(max_digits=10, decimal_places=2)
  fare_snapshot      JSONField or immutable pricing fields: server rule and version
  phone_number       CharField(max_length=15)  # normalized attempted M-Pesa number
  status             Char states above
  checkout_request_id CharField(max_length=64, blank=True, unique=True, null=True)
  merchant_request_id CharField(max_length=64, blank=True, unique=True, null=True)
  mpesa_receipt_number CharField(max_length=64, blank=True, null=True)
  result_code        CharField(max_length=16, blank=True)
  result_desc        TextField(blank=True)
  callback_token_digest CharField(max_length=64, blank=True) # if callback URL token used
  journey            OneToOneField(journeys.JourneySession, null=True, blank=True,
                                   on_delete=SET_NULL, related_name="payment")
  initiated_at       DateTimeField(null=True, blank=True)
  completed_at       DateTimeField(null=True, blank=True)
  expires_at         DateTimeField
  created_at         DateTimeField(auto_now_add=True)
  updated_at         DateTimeField(auto_now=True)

Constraints:
- Exactly one active attempt per passenger via a PostgreSQL partial unique constraint
  or a separate ActivePaymentAttempt unique mapping; document the production DB.
- PaymentAttempt.checkout_request_id and merchant_request_id are unique when present.
- Journey is unique through OneToOneField.
- Add indexes for pending expiration and trip/destination reconciliation.

PaymentEvent
  payment            FK PaymentAttempt (PROTECT/CASCADE only after reconciliation policy)
  kind               CharField (initiation, callback, query, timeout, journey_created, reconciliation)
  payload_digest     CharField(max_length=64)
  payload_redacted   JSONField(blank=True)
  created_at         DateTimeField(auto_now_add=True)
```

### §6.3 — Integration-point replacement

Replace the table with:

```text
journeys/views.py:select_destination
  1. Validate destination stage belongs to trip route and trip is ACTIVE.
  2. If a successful paid JourneySession exists for passenger/trip/destination,
     resume it; otherwise create an immutable PaymentAttempt and redirect to
     payment:start by attempt ID, never by separate free-form trip/destination fields.
  3. Do not close a different-trip active journey before verified success.

payment/views.py
  Implement payment_start, payment_status, payment_status_json, mpesa_callback,
  payment_receipt, and payment_history. Status and receipt views are login-required
  and owner-filtered. Callback is POST-only and CSRF-exempt.

Journeys/views.py:post-success hook
  Move previous-journey closure and new journey creation into one transaction only
  after supplier verification. Lock the attempt and passenger; close previous journey
  only after the new journey can be created, then bind both via the OneToOne link.

config/settings.py / config/urls.py
  Register payment and add Daraja settings, callback token secret, STK timeout,
  pending timeout, and query interval from environment. Preserve public-host derivation.

Templates/JS
  Change stage button copy to Continue to payment. Carry no client-supplied amount,
  destination, or status. Add no-store status/receipt headers and canonical cache-busting.

sw.js
  Explicitly bypass /payment/ navigation/JSON/receipt/cache. Network fetch for these
  pages must never fall through to the cached offline shell.
```

### §6.4 — Daraja service replacement

Replace the STK Push/callback/query bullets with:

```text
- OAuth: cache tokens according to expiry, with a lock or de-duplication for refresh.
- STK Push: build payload only on the server from the PaymentAttempt snapshot. Confirm
  official field names/types for Amount, TransactionType, PartyA, PartyB, and shortcode.
- Initiation: persist the exact result; on Daraja HTTP/transport failure mark/reconcile
  safely and never leave an unexplained pending row.
- Callback: require POST, CSRF exemption, bounded payload parsing, callback secret/token
  validation if supported, and lookup by both merchant and checkout identifiers. Verify
  amount, phone, shortcode, trip, destination, and result fields against the attempt.
  Independently call STK Query where callback evidence is ambiguous or conflicting.
- Verification: callback alone is not sufficient for a journey to be created. Query fallback
  is required for stale states and suspected success; payment success is only set after
  supplier evidence is internally consistent.
- STK Query: support success, terminal failure/cancellation, and pending/unknown results
  with explicit backoff. Store receipt only if returned; do not require it for verified
  success if official query response omits it.
- Concurrency: lock PaymentAttempt, verify status guard, create journey and close prior
  journey atomically, then create notifications only after commit or with deduplicated
  post-commit work.
- Reconciliation: management command expires/query attempts, reports paid_pending_journey,
  and is scheduled by Render cron/job/worker.
```

### §6.5 — Canonical URLs

Replace the URL table with:

```text
| URL | View | Purpose |
|---|---|---|
| /payment/start/<int:attempt_id>/ | payment_start | GET/POST confirmation for an existing immutable attempt |
| /payment/status/<int:payment_id>/ | payment_status | Live status screen |
| /payment/status/<int:payment_id>/json/ | payment_status_json | Owner-only JSON with status, journey_id, result_desc |
| /payment/callback/ | mpesa_callback | Public Daraja POST callback |
| /payment/receipt/<int:payment_id>/ | payment_receipt | Owner-only receipt |
| /payment/history/ | payment_history | Owner-only payment history |
```

Remove `/payment/<id>/status/` from the design and all polling code. The status JSON must not expose token, callback, or raw supplier payload.

### §6.6 — Security/race replacement

Replace with:

```text
- Amount, fare, trip, destination, phone normalization, and status are server-controlled.
- Callback authentication must use a secret callback token or Daraja-compatible mechanism
  when available, plus CheckoutRequestID/MerchantRequestID, amount/phone/shortcode checks,
  and STK Query verification. No identifier or public view may be enough by itself.
- Use transaction.atomic() and deterministic row locks for attempt, passenger, existing
  journey, and trip. Test SQLite behavior and require PostgreSQL in production if partial
  unique constraints/advisory behavior are relied upon.
- All payment HTML/JSON/receipt responses use login/owner checks and Cache-Control: no-store.
- Add rate limits for start/status/callback endpoints and bounded parsing/logging.
- Never save an edited phone to profile unless a successful supplier verification proves
  that number for this attempt and the unique update succeeds atomically.
```

### §8 — Open decisions

Add/replace decisions with:

```text
1. Fare: choose flat fare or origin-to-destination fare. If staged, define and implement
   origin capture and the fare authority now; do not leave origin_stage nullable in v1.
2. Profile phone: keep separate or save only verified success; decide uniqueness/verification behavior.
3. Merchant account: PayBill or Till, exact shortcode, passkey, environment, TransactionType,
   PartyB, callback URL, and official sandbox/production account configuration.
4. Existing journey: whether a previously paid journey may be resumed on the same trip.
5. Timeout: exact pending/query/expiry windows and the reconciliation path for proven success.
6. Production database: PostgreSQL vs SQLite; if PostgreSQL, verify DATABASE_URL on Render.
7. Refund policy: who reconciles paid_pending_journey and how refunds/retries are represented.
8. Origin stage: if fare is stage-based, when and how is it snapshot for the passenger.
```

## Questions requiring answers before coding

1. Is v1 fare constant or origin-to-destination? If stage-based, where is boarding/origin stage captured and who owns fare data?
2. PayBill or Till (Buy Goods), and what exact Daraja transaction type/PartyB will the official merchant credentials require?
3. Which database is authoritative in local and Render deployments, and is `DATABASE_URL` explicitly connected to the Render PostgreSQL service?
4. Should an existing paid journey be resumable on the same trip, and should switching matatus close the old journey only after successful payment?
5. What exact pending timeout, STK Query interval, and reconciliation/refund SLA should apply?
6. Is a callback secret token supported/desired, or will callback validation rely on identifiers plus STK Query?
7. May an unverified editable number be saved to profile, or must the profile phone remain separate and unverified?
8. What amount precision and integer/string representation does the official Daraja endpoint accept for this merchant configuration?
9. Does STK Query reliably return a receipt number in sandbox and production? What fallback reconciliation is acceptable?
10. Which user role can reconcile paid-but-no-journey states, and is any refund external to v1?

## Daraja verification status

- Official extraction/verification: **UNVERIFIED** because the Safaricom documentation endpoints were unreachable or yielded no meaningful content.
- Safaricom-specific conclusions marked UNVERIFIED: amount JSON type/precision, PayBill vs Till `TransactionType`/`PartyB`, whether STK Query includes `MpesaReceiptNumber`, and any callback signature mechanism.

5. **Overengineering:** removed from v1. A separate `PaymentEvent`, callback-secret digest, raw payload table, and fare_snapshot JSON are not mandatory if `Payment` stores the fare rule ID/amount and essential supplier fields. Exact directed `FareRule` and immutable amount snapshot are necessary. A-01 remains relevant in the same-trip payment-link interpretation and is enforced by the journey-gating rule.

**Supersession note:** the earlier “Exact replacement text” below is retained as the original review, but the final decisions above supersede any section that proposes fare_snapshot JSON, callback_token_digest, PostgreSQL-only uniqueness, PaymentEvent as v1-required, or a callback shortcode check.
