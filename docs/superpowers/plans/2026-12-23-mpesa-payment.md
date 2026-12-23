# Matatu254 `payment` App (M-Pesa STK Push) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Require passengers to pay via M-Pesa STK Push after choosing a destination stage and before a `JourneySession` is created.

**Architecture:** New `payment` Django app with `FareRule` (admin-managed directed stage-to-stage fares) and `Payment` (state machine, immutable fare snapshot, supplier identifiers, optional `JourneySession` OneToOne link). `journeys:select_destination` creates a phone-less `draft`; `payment_start` collects/confirms the phone and initiates Daraja STK Push; callback and STK Query drive idempotent verification and atomic journey creation. Existing `journeys` tracking behaviour is unchanged except for the gating hook.

**Tech Stack:** Django 5.2.19, Python 3.13, SQLite (local; `dj-database-url` for deployment), `requests`, Django admin, vanilla JS PWA service worker.

**Spec:** `PAYMENT_APP_PLAN.md` (plus `plans/payment-plan-review.md` audit notes). User rulings in `docs/mpesa_prompt.md` override the spec where inconsistent.

## Global Constraints

- Branch `mpesa_payment` from `master` at `4525003`; never push or merge.
- Never commit secrets; read them from environment variables and document names in `.env.example`.
- Do not print tokens, passkeys or full phone numbers in logs.
- Fare is never taken from request data; A→B and B→A are separate `FareRule` rows.
- Fares must be whole shillings, at least 1.
- No `JourneySession` for `draft`, `failed`, `cancelled`, `timed_out` or `initiation_unknown`.
- All HTTP calls to Daraja are mocked in tests; no real STK Push without explicit user go-ahead.
- Do not add `PaymentEvent`, callback-secret digest, or features/dependencies not requested by the spec.

---

## File Structure

- `payment/__init__.py`, `payment/apps.py` — app config.
- `payment/models.py` — `FareRule`, `Payment`, status choices, constraints.
- `payment/migrations/0001_initial.py` — generated migration.
- `payment/admin.py` — read-only `PaymentAdmin`, editable `FareRuleAdmin`.
- `payment/forms.py` — phone confirmation form.
- `payment/phone.py` — Kenyan M-Pesa phone normalisation.
- `payment/fares.py` — origin-stage derivation and directed fare lookup.
- `payment/mpesa.py` — Daraja OAuth token cache, STK Push, STK Query, typed errors.
- `payment/services.py` — draft creation, initiation, callback/query verification, idempotent transitions, atomic journey creation.
- `payment/views.py` — `payment_start`, `payment_status`, `payment_status_json`, `mpesa_callback`, `payment_receipt`, `payment_history`.
- `payment/urls.py` — canonical URL patterns with `app_name = "payment"`.
- `payment/management/commands/reconcile_payments.py` — stale pending / unknown reconciliation.
- `payment/tests/` — focused test modules per behaviour.
- `templates/payment/` — confirm, status, receipt, history templates.
- `config/settings.py`, `config/urls.py`, `.env.example` — registration and env config.
- `journeys/views.py`, `templates/journeys/stages.html`, `templates/journeys/tracking.html`, `templates/accounts/profile.html`, `static/js/destination-select.js`, `sw.js` — integration hooks and UI links.

---

## Phase 0 — Audit (done before implementation)

- [x] Create branch `mpesa_payment` from `4525003`, save `docs/mpesa_prompt.md`, `docs/mpesa_progress.md`, this plan.
- [x] Verify every cited file/symbol/behaviour; record baseline test output (78 tests, 5 pre-existing failures).
- [ ] **GATE:** obtain user approval of the origin-stage derivation method (no safe journey-independent method exists today).
- [ ] **GATE:** obtain official Daraja documentation for payloads/result codes (UNVERIFIED).

## Phase 1 — Models

### Task 1: `FareRule` and `Payment` models + migration

**Files:** Create `payment/__init__.py`, `payment/apps.py`, `payment/models.py`, `payment/migrations/0001_initial.py`; Modify `config/settings.py` (`INSTALLED_APPS`).

**Interfaces:**
- Produces: `payment.models.FareRule`, `payment.models.Payment`, `Payment.Status` (including `draft`, `pending`, `initiation_unknown`, `success`, `failed`, `cancelled`, `timed_out`, `paid_pending_journey`).

- [ ] **Step 1:** Write failing model/constraint tests in `payment/tests/test_models.py` covering: active-only unique `(origin_stage, destination_stage)` (`condition=Q(active=True)`), whole-shilling `amount >= 1`, conditional unique active attempt over `draft`/`pending`/`initiation_unknown`, unique checkout/merchant IDs when present, `phone_number` blank allowed, `journey` OneToOne `SET_NULL`, FK `PROTECT` on passenger/trip/origin/destination/fare_rule.
- [ ] **Step 2:** Run `.venv/bin/python manage.py test payment.tests.test_models -v 2`; verify FAIL (module missing).
- [ ] **Step 3:** Implement `payment/models.py` and `payment/apps.py`; add `'payment'` to `INSTALLED_APPS`; run `makemigrations payment`.
- [ ] **Step 4:** Run `.venv/bin/python manage.py test payment.tests.test_models -v 2`; verify PASS.

### Task 2: Admin configuration

**Files:** Create `payment/admin.py`.

- [ ] **Step 1:** Write failing admin tests in `payment/tests/test_admin.py`: `PaymentAdmin` is read-only (list/detail, no add/change/delete permissions), shows `initiation_unknown` and `paid_pending_journey`; `FareRuleAdmin` is editable (list_display, list_filter, form validation).
- [ ] **Step 2:** Run test module; verify FAIL.
- [ ] **Step 3:** Implement `PaymentAdmin` (`has_add_permission`/`has_change_permission`/`has_delete_permission` return False, `readonly_fields = fields`, list_display/list_filter) and `FareRuleAdmin`.
- [ ] **Step 4:** Run test module; verify PASS.

## Phase 2 — Fare and phone

### Task 3: Origin derivation and directed fare lookup

**Files:** Create `payment/fares.py`.

**Interfaces:**
- Consumes: `trips.ActiveTrip`, `r_outes.Stage`, `r_outes.routes_services.along_track_position`, `core.geo.haversine_distance_m`, `payment.models.FareRule`.
- Produces: `derive_origin_stage(trip) -> Stage | None`, `resolve_fare_rule(trip, destination_stage) -> FareRule | None` (raises/returns None on missing GPS, unsafe match, missing rule, or non-route destination).

- [ ] **Step 1:** Write failing tests in `payment/tests/test_fares.py`: missing GPS blocked; stale GPS blocked if rule requires; vehicle matching stage along route corridor; vehicle far off corridor blocked; destination not on route blocked; A→B and B→A separate rules; inactive rule ignored; both stages must belong to `trip.route`.
- [ ] **Step 2:** Run test module; verify FAIL.
- [ ] **Step 3:** Implement `derive_origin_stage` using the approved method (Phase 0 gate) and `resolve_fare_rule`.
- [ ] **Step 4:** Run test module; verify PASS.

### Task 4: Kenyan phone normalisation

**Files:** Create `payment/phone.py`, `payment/forms.py`.

**Interfaces:**
- Produces: `normalize_kenyan_phone(raw: str) -> str | None` returning `2547XXXXXXXX` / `2541XXXXXXXX`, `PhoneConfirmForm` with explicit confirmation checkbox and editable phone.

- [ ] **Step 1:** Write failing tests in `payment/tests/test_phone.py`: `0712345678`, `+254712345678`, `254712345678`, `712345678`, spaces/dashes normalise to `254712345678`; rejects short/long/invalid prefixes/non-digits.
- [ ] **Step 2:** Run test module; verify FAIL.
- [ ] **Step 3:** Implement `normalize_kenyan_phone` and `PhoneConfirmForm`.
- [ ] **Step 4:** Run test module; verify PASS.

### Task 5: Draft creation and `select_destination` hook

**Files:** Create `payment/services.py` (draft helpers); Modify `journeys/views.py:73-99`, `templates/journeys/stages.html`, `static/js/destination-select.js`.

**Interfaces:**
- Produces: `create_draft_payment(user, trip, destination_stage, fare_rule) -> Payment`, `cancel_active_draft(user)`.

- [ ] **Step 1:** Write failing tests in `payment/tests/test_drafts.py`: `select_destination` creates `draft` with `phone_number=""` and server-side amount; request-supplied `amount`/`fare_rule` ignored; missing GPS or missing fare rule blocks without creating a journey or draft; old journey stays open for draft/failed/cancelled/timed_out/unknown; choosing destination again cancels old draft and creates new one; `pending`/`initiation_unknown` blocks new draft; stage button copy is "Continue to payment" and JS submits no fare.
- [ ] **Step 2:** Run test module; verify FAIL.
- [ ] **Step 3:** Implement draft services and `select_destination` hook; update copy.
- [ ] **Step 4:** Run test module plus `journeys` and `r_outes` test modules; verify no new failures beyond baseline.

## Phase 3 — Daraja client

> **GATE:** Do not implement payloads/result codes until official Safaricom Daraja docs are pasted by the user. Everything below is UNVERIFIED.

### Task 6: Settings and typed errors

**Files:** Modify `config/settings.py`, `.env.example`; Create `payment/mpesa.py`.

- [ ] **Step 1:** Write failing tests for env-driven settings (no secrets in code), typed errors (`MpesaAuthError`, `MpesaInitiationError`, `MpesaInitiationUnknownError`, `MpesaQueryError`, `MpesaTransportError`).
- [ ] **Step 2:** Run test module; verify FAIL.
- [ ] **Step 3:** Implement settings + typed errors; document env var names in `.env.example`.
- [ ] **Step 4:** Run test module; verify PASS.

### Task 7: Token cache, STK Push, STK Query (HTTP mocked)

**Files:** Create `payment/mpesa.py`.

- [ ] **Step 1:** Write failing tests mocking `requests` for: token caching until expiry, de-duplicated refresh, STK Push payload from snapshot (no client amount), CheckoutRequestID missing -> typed error, STK Query success/still-processing/failure/transport error.
- [ ] **Step 2:** Run test module; verify FAIL.
- [ ] **Step 3:** Implement client using only confirmed official field names/URLs/result codes.
- [ ] **Step 4:** Run test module; verify PASS.

### Task 8: Phone confirmation and initiation in `payment_start`

**Files:** Modify `payment/views.py`, `payment/urls.py`, `payment/services.py`; Create `templates/payment/confirm.html`.

- [ ] **Step 1:** Write failing tests: prefill from `User.phone_number`, no write-back to `User.phone_number`, confirmation required, normalized phone saved on draft, `pending` only with CheckoutRequestID, definite rejection -> `failed`, unknown/timeout -> `initiation_unknown` with `expires_at` 3 minutes, `initiation_unknown` blocks new attempts until expiry.
- [ ] **Step 2:** Run test module; verify FAIL.
- [ ] **Step 3:** Implement `payment_start` GET/POST and initiation service; add `no-store` headers.
- [ ] **Step 4:** Run test module; verify PASS.

**Checkpoint:** load `requesting-code-review` after Phase 3.

## Phase 4 — Callback and confirmation

### Task 9: Idempotent callback and STK Query verification

**Files:** Modify `payment/views.py`, `payment/services.py`, `payment/urls.py`.

- [ ] **Step 1:** Write failing tests: duplicate callback creates exactly one journey; callback plus query creates exactly one journey; forged callback (wrong IDs or amount) changes nothing; verified query success without callback creates journey; check amount and phone only where supplier response contains them; still-processing query or transport error leaves `pending`; failure callback with no metadata handled safely.
- [ ] **Step 2:** Run tests; verify FAIL.
- [ ] **Step 3:** Implement `mpesa_callback` (`@csrf_exempt`, `@require_POST`, bounded JSON) and `verify_payment` under `transaction.atomic()` with `select_for_update()` + OneToOne guard.
- [ ] **Step 4:** Run tests; verify PASS.

### Task 10: Atomic journey creation, old journey close, `paid_pending_journey`, late success

**Files:** Modify `payment/services.py`, `journeys/views.py`.

- [ ] **Step 1:** Write failing tests: success closes previous active journey atomically with new journey creation; success after trip ended gives `paid_pending_journey` and keeps old journey open; late success after `timed_out` is handled once; no `JourneySession` for draft/failed/cancelled/timed_out/unknown; status JSON owner-only.
- [ ] **Step 2:** Run tests; verify FAIL.
- [ ] **Step 3:** Implement atomic journey creation and status transition guards.
- [ ] **Step 4:** Run tests; verify PASS.

**Checkpoint:** load `requesting-code-review` after Phase 4.

## Phase 5 — Passenger UI

### Task 11: Status, polling, receipt, history, links, `sw.js`

**Files:** Create `templates/payment/{status,receipt,history}.html`, `static/js/payment-status.js`; Modify `templates/journeys/tracking.html`, `templates/accounts/profile.html`, `sw.js`.

- [ ] **Step 1:** Write failing tests: status page shows "Check your phone for the M-Pesa prompt", amount, origin, destination, phone; JSON poll limited to status/result description/journey ID/amount/receipt with `no-store`; one user cannot view another user's payment, receipt or status JSON; history and receipt links on tracking/profile; `/payment/` bypasses cache-first PWA handling and `CACHE_NAME` bumped.
- [ ] **Step 2:** Run tests; verify FAIL.
- [ ] **Step 3:** Implement views/templates/JS and `sw.js` bypass.
- [ ] **Step 4:** Run tests; verify PASS.

## Phase 6 — Reconciliation command and final check

### Task 12: Reconciliation command and full verification

**Files:** Create `payment/management/commands/reconcile_payments.py`; Update `docs/mpesa_progress.md`.

- [ ] **Step 1:** Write failing tests: `initiation_unknown` past `expires_at` becomes `timed_out` with note "never verified"; `pending` past 3-minute window queried via STK Query; still-processing/transport error leaves `pending`; terminal query results applied idempotently; no secrets or full phone numbers logged.
- [ ] **Step 2:** Run tests; verify FAIL.
- [ ] **Step 3:** Implement management command.
- [ ] **Step 4:** Run full test suite, `manage.py check`, `makemigrations --check --dry-run`; verify results.
- [ ] **Step 5:** Walk `docs/mpesa_progress.md` checklist line by line, recording proving file and test for each item.

**Checkpoint:** load `verification-before-completion` and `requesting-code-review` after Phase 6.
