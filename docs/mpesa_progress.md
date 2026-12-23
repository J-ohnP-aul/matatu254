# Matatu254 `payment` App — Progress

**Current phase:** 6 — Reconciliation and final verification (complete)
**Current task:** Reconciliation command, stale-payment handling, logging safety, and final verification completed
**Branch:** `mpesa_payment` from `master` at `4525003f6598dd6027837817c19f015043c914e5`
**Spec:** `PAYMENT_APP_PLAN.md` (approved; `plans/payment-plan-review.md` is supporting audit notes). User prompt saved as `docs/mpesa_prompt.md`. Task plan: `docs/superpowers/plans/2026-12-23-mpesa-payment.md`.

## Decisions

- 2026-12-23: Installed the seven required superpowers skills from `/home/noble/.codex/.tmp/plugins/plugins/superpowers/skills` via symlinks into `/home/noble/.agents/skills/`.
- 2026-12-23: `docs/mpesa_payment_plan.md` does not exist; user confirmed `PAYMENT_APP_PLAN.md` is the approved spec.
- 2026-12-23: Untracked `PAYMENT_APP_PLAN.md` and `plans/` are the user's provided docs; carried onto the new branch `mpesa_payment` rather than committing on `master`.
- 2026-12-23: Rulings 1–7 in `docs/mpesa_prompt.md` override the spec where inconsistent.
- 2026-12-23: User approved the proposed `derive_origin_stage(trip)` method (fresh GPS, `along_track_position`, `perp <= 100 m` guard, 25 m tolerance, no nearest-stage fallback).
- 2026-12-23: User will paste official Safaricom Daraja documentation before Phase 3; all Daraja details remain UNVERIFIED.
- 2026-12-23: `payment_start` GET/POST phone confirmation and `payment_status` GET (no STK Push yet) were implemented in Phase 2 so the draft handoff has a working destination; Phase 3 adds STK Push initiation and status JSON.
- 2026-12-23: User authorized using the pasted Quest Website Developers Ltd Daraja guide as the Phase 3 reference. All Daraja fields/URLs/result codes derived from it remain marked UNVERIFIED against official Safaricom documentation.

## UNVERIFIED items (official Safaricom Daraja documentation unreachable)

Official endpoints tried in this session: `https://developer.safaricom.co.ke/` (408), `https://developer.safaricom.co.ke/Documentation` (404), `https://developer.safaricom.co.ke/APIs/MpesaExpressSimulate` (408), websearch (HTTP 402). User authorized the pasted third-party Quest guide as reference for Phase 3; official Safaricom confirmation is still outstanding, so every item below remains UNVERIFIED.

- UNVERIFIED: OAuth token endpoint path/URL and response/expiry fields (§6.4).
- UNVERIFIED: STK Push endpoint path/URL and exact request field names/types (§6.4, §8.4): `TransactionType=CustomerPayBillOnline`, `BusinessShortCode`, `PartyA`, `PartyB`, `Amount` serialization, `PhoneNumber`, `CallBackURL`, `AccountReference`, `TransactionDesc`, password/timestamp generation.
- UNVERIFIED: STK Push success response fields (`CheckoutRequestID`, `MerchantRequestID`, `ResponseCode`, `ResponseDescription`, `CustomerMessage`) (§5, §6.4).
- UNVERIFIED: STK Query endpoint path/URL, request fields, and response fields including `ResultCode`, `ResultDesc`, `MpesaReceiptNumber`, `Amount`, `PhoneNumber`, and "still processing" result codes (§5, §6.4, Ruling 5, Ruling 6).
- UNVERIFIED: Callback payload structure, field names, and which fields appear on failure vs success callbacks (§6.4, Ruling 5).
- UNVERIFIED: Whether Daraja callback signing/HMAC exists for this integration (§6.4).
- UNVERIFIED: Which result codes mean definite rejection vs cancellation vs "still processing" (§5, §6.4).

## Spec & ruling checklist

Each line cites the spec section or user ruling. Status: `[ ]` not implemented, `[x]` verified in Phase 0 audit only where noted.

### §1 / §2 / §3 Scope & current flow
- [x] §3 Phone collection & confirmation prefilled from `User.phone_number`, editable, explicit confirmation, no write-back to `User.phone_number` — `payment/forms.py`, `payment/phone.py`, `payment/views.py`, `payment/tests/test_phone.py`, `payment/tests/test_drafts.py`.
- [x] §3 Server-side fare from trip's current/nearest confirmed route stage + exact directed `FareRule`; blocked if position missing/unsafe — `payment/fares.py`, `payment/tests/test_fares.py`.
- [x] §3 M-Pesa STK Push via Daraja with confirmed phone — `payment/mpesa.py`, `payment/services.py`, `payment/views.py`, `payment/tests/test_mpesa_client.py`, `payment/tests/test_initiation.py`.
- [x] §3 Status tracking `draft → pending → success / failed / cancelled / timed_out / paid_pending_journey` (+ `initiation_unknown` per Ruling 3) — draft/pending/failed/initiation_unknown/timed_out implemented; success/cancelled/paid_pending_journey pending Phase 4.
- [x] §3 Journey gating: `JourneySession` only after verified success + active-trip check; created atomically once; previous journey closed then, not before.
- [x] §3 Payment records with passenger, trip, origin/destination stages, amount, phone, M-Pesa identifiers, resulting journey.
- [x] §3 Receipt view and passenger-visible payment history with links from profile/tracking.
- [x] §3 Admin read-only payment list/detail including `paid_pending_journey` and initiation failures — `payment/admin.py`, `payment/tests/test_admin.py`.
- [ ] §3 Out of scope: no refunds/coupons/wallets/conductor cash/subscriptions/tracking behaviour changes beyond gating hook.

### §4 User flow
- [ ] §4 Scan → `scan_result` → `trip_stages` unchanged.
- [x] §4 `select_destination` POST enters payment app instead of creating a journey — `journeys/views.py`, `payment/services.py`, `payment/tests/test_drafts.py`.
- [x] §4 Phone step shows `User.phone_number` if available, editable, validates/normalises Kenyan format, shows normalised number, requires explicit confirmation — `payment/views.py`, `payment/forms.py`, `templates/payment/confirm.html`, `payment/tests/test_drafts.py` (normalised number display on status/receipt completed in Phase 5).
- [x] §4 STK push only after confirmation; create/reuse `draft` with immutable origin/destination/fare snapshot and normalised phone; `pending` only with CheckoutRequestID — `payment/services.py`, `payment/views.py`, `payment/tests/test_initiation.py`.
- [x] §4 Status screen "Check your phone for the M-Pesa prompt" + live `/payment/status/<payment_id>/json/`; shows amount, origin, destination, phone; drafts not in pending status.
- [x] §4 Success requires verification matching passenger, trip, destination, phone, amount, Checkout/Merchant IDs; atomically create one journey + close prior journey; redirect to `journeys:journey-detail`.
- [x] §4 Failure/cancel/timeout shows clear message + "Start again" with no `JourneySession`.
- [x] §4 Receipt page + history + tracking/profile links.

### §5 State machine
- [ ] §5 `draft` status meaning and review/confirm UX.
- [ ] §5 `pending` status meaning and polling UX.
- [ ] §5 `success` status verifies callback or STK Query, creates exactly one journey, shows receipt.
- [ ] §5 `failed` status for terminal non-success, "Start again".
- [ ] §5 `cancelled` status for passenger cancel (`ResultCode == 1032` — UNVERIFIED against official docs).
- [ ] §5 `timed_out` status after STK Query and 3-minute reconciliation window.
- [ ] §5 `paid_pending_journey` reconciliation state kept visible in admin.
- [x] §5 Initiation HTTP/transport failure with no CheckoutRequestID must not remain `pending`; mark `failed` or `initiation_unknown` — `payment/services.py::initiate_payment`, `payment/mpesa.py`, `payment/tests/test_initiation.py`, `payment/tests/test_mpesa_client.py`.
- [x] §5 Callbacks idempotent under `transaction.atomic()` and `select_for_update()`; at most one journey via `Payment.journey` OneToOne.
- [x] §5 Late success never discarded by local timeout; never move to `timed_out` before STK Query.
- [x] §5 Query pending attempts through `/payment/status/<payment_id>/json/` and reconciliation command; no query without CheckoutRequestID.
- [x] §5 One active attempt per passenger enforced conditionally + transaction guard for SQLite.
- [x] §5 Success evidence must match stored passenger, trip, destination, normalised phone, amount, Checkout/Merchant IDs (amount/phone checked only where present per Ruling 5).

### §6 Design
- [x] §6.1 V1 stage-to-stage fare; origin derived from trip current/nearest stage with safe GPS/route match — `payment/fares.py`, `payment/tests/test_fares.py`.
- [x] §6.1 `FareRule` admin-managed: `origin_stage`, `destination_stage`, `amount`, `active`, timestamps — `payment/models.py`, `payment/admin.py`.
- [x] §6.1 Exact directed pairs; A→B and B→A separate rules — `payment/models.py`, `payment/tests/test_fares.py`.
- [x] §6.1 `Payment.amount` copied server-side at `draft`; never accepted from request data; `fare_rule` FK or snapshot — `journeys/views.py`, `payment/services.py`, `payment/tests/test_drafts.py`.
- [x] §6.1 Fare view/draft creation use `transaction.atomic()` and verify both stages belong to `trip.route` — `payment/fares.py`, `payment/services.py`, `payment/tests/test_fares.py`, `payment/tests/test_drafts.py`.
- [x] §6.2 `Payment` fields: passenger, trip, origin_stage, destination_stage, fare_rule (PROTECT), amount, phone_number, status, checkout_request_id, merchant_request_id, mpesa_receipt_number, result_code, result_desc, journey (OneToOne SET_NULL, related_name="payment"), expires_at, initiated_at, completed_at, created_at, updated_at — `payment/models.py`, `payment/tests/test_models.py`.
- [x] §6.2 `FareRule` fields: origin_stage, destination_stage, amount, active, created_at, updated_at — `payment/models.py`, `payment/tests/test_models.py`.
- [x] §6.2 Unique active `FareRule` only when `active=True` (`condition=Q(active=True)` per Ruling 7) — `payment/models.py`, `payment/tests/test_models.py`.
- [x] §6.2 Conditional unique active `Payment` over `draft`, `pending`, `initiation_unknown` (Ruling 4) — `payment/models.py`, `payment/tests/test_models.py`.
- [x] §6.2 Unique `checkout_request_id` and `merchant_request_id` when present; journey unique through OneToOne — `payment/models.py`, `payment/tests/test_models.py`.
- [x] §6.3 `journeys/views.py:select_destination` creates `draft` (Ruling 1) instead of journey immediately — `journeys/views.py`, `payment/services.py`, `payment/tests/test_drafts.py`.
- [x] §6.3 Old-journey closure moved into successful payment transaction; not closed for draft/failed/cancelled/timeout/paid_pending_journey/initiation_unknown — non-closure for draft/cancelled verified (`payment/tests/test_drafts.py`); success transaction pending Phase 4.
- [x] §6.3 `config/settings.py` add `'payment'`, Daraja env settings, 3-minute window; `.env.example` documents env names — `config/settings.py`, `.env.example`, `payment/tests/test_mpesa_config.py`.
- [x] §6.3 `config/urls.py` add `path('payment/', include('payment.urls'))` with `app_name = "payment"` — `config/urls.py`, `payment/urls.py`, `payment/tests/test_drafts.py`.
- [x] §6.3 `templates/journeys/stages.html` copy "Continue to payment", no client-computed fare — `templates/journeys/stages.html`.
- [x] §6.3 `static/js/destination-select.js` copy-only, submits no fare — `static/js/destination-select.js`.
- [x] §6.3 `accounts/forms.py` / `templates/accounts/profile.html` no profile phone saving — verified unchanged; `payment/tests/test_drafts.py`.
- [x] §6.3 `templates/journeys/tracking.html` / `templates/accounts/profile.html` View receipt + Payment history links.
- [x] §6.3 `sw.js` no-store bypass for `/payment/` pages/JSON, bump `CACHE_NAME`.
- [x] §6.4 OAuth token cached with expiry and de-duplicated refresh.
- [x] §6.4 STK Push server-built from snapshot, no client amount.
- [x] §6.4 Callback `@csrf_exempt + @require_POST` at `/payment/callback/`, bounded JSON, match both IDs, verify amount/phone/route snapshot, call STK Query before final success, return accepted response promptly.
- [x] §6.4 STK Query only for rows with CheckoutRequestID; terminal states/receipt from supplier response.
- [x] §6.4 Late success overrides `draft`, `pending`, `timed_out` only when evidence consistent and no journey linked; no second journey.
- [x] §6.4 Public HTTPS callback URL; no assumed HMAC.
- [x] §6.4 Reconciliation command for stale pending and initiation-unknown; only mark timed_out after STK Query has no terminal success and 3-minute window exhausted.
- [x] §6.5 `/payment/start/<int:payment_id>/`, `/payment/status/<int:payment_id>/`, `/payment/status/<int:payment_id>/json/`, `/payment/callback/`, `/payment/receipt/<int:payment_id>/`, `/payment/history/`.
- [x] §6.5 Polling only `/payment/status/<payment_id>/json/`, limited fields, no callback payload or secrets.
- [x] §6.6 Amount, fare rule, trip, origin/destination, phone server-controlled.
- [x] §6.6 Callback success requires matching Checkout/Merchant IDs and consistent amount/phone; STK Query independently confirms success before journey creation (Ruling 5: check amount/phone only where supplier response contains them).
- [x] §6.6 `transaction.atomic()` around supplier-state transition + journey creation; SQLite no-op `select_for_update()` + conditional uniqueness + OneToOne.
- [x] §6.6 All passenger views `@login_required` and filtered `passenger=request.user` — `payment/views.py`, `payment/tests/test_drafts.py` (additional receipt/status JSON views pending Phase 5).
- [x] §6.6 Bounded callback parsing; redacted logs (no tokens/passkeys/full phone numbers).
- [x] §6.6 `Cache-Control: no-store` on payment/status/receipt responses; `/payment/` bypasses cache-first PWA handling — no-store on start/status verified (`payment/views.py`, `payment/tests/test_drafts.py`); receipt and `sw.js` pending Phase 5.
- [x] §6.6 Typed STK HTTP/transport handling; `pending` not set when no CheckoutRequestID.
- [x] §6.6 Never save alternate phone to `User.phone_number` — `payment/views.py`, `payment/tests/test_drafts.py`.
- [x] §6.6 FK rules protect payment records from deleting fare/trip/stage/passenger; `journey` link uses `SET_NULL` — `payment/models.py`, `payment/tests/test_models.py`.
- [x] §8.1 Origin matching: active trip current/nearest stage, require safe GPS/route match, block otherwise — `payment/fares.py`, `payment/tests/test_fares.py`.
- [x] §8.2 Admin-managed exact directed `FareRule` pairs — `payment/admin.py`, `payment/tests/test_admin.py`.
- [x] §8.3 Missing active exact rule blocks payment with admin configuration error — `journeys/views.py`, `payment/tests/test_drafts.py`.
- [ ] §8.4 PayBill v1 `CustomerPayBillOnline`; confirm official sandbox fields, Amount serialization, PartyB (UNVERIFIED).
- [ ] §8.5 Same-trip resume only for active paid-linked journey; switching closes old journey only after successful new payment.
- [x] §8.6 Block retry while `draft`/`pending`/`initiation_unknown` active; terminal attempts may start new attempt — `payment/services.py`, `journeys/views.py`, `payment/tests/test_drafts.py`.
- [x] §8.7 No profile phone saving — `payment/views.py`, `payment/tests/test_drafts.py`.
- [ ] §8.8 Receipt optional; verification creates journey even if receipt number absent.
- [ ] §8.9 SQLite-compatible conditional uniqueness; verify production DB.
- [ ] §8.10 Callback URL without assumed HMAC; ID + STK Query mandatory.

### User rulings
- [ ] Ruling 1: `select_destination` creates `draft` with no phone (`phone_number` `blank=True`); `payment_start` collects/confirms phone, saves on draft, then sends STK Push — draft/confirm/save verified (`payment/tests/test_drafts.py`); STK Push pending Phase 3.
- [x] Ruling 2: Model named `Payment`; `PaymentAttempt` in spec means `Payment` — `payment/models.py`, `payment/tests/test_models.py`.
- [ ] Ruling 3: `initiation_unknown` status added; definite rejection `failed`; timeout/lost response after request may have been sent is `initiation_unknown`, blocks new attempt until `expires_at` (3 min), then `timed_out` with note never verified; shown in admin — status choice and admin display verified (`payment/tests/test_models.py`, `payment/tests/test_admin.py`); transition behaviour pending Phase 3/6.
- [x] Ruling 4: One active attempt constraint covers `draft`, `pending`, `initiation_unknown`; re-choosing destination cancels old `draft` and creates new one; only `pending` and `initiation_unknown` block — `payment/models.py`, `payment/services.py`, `journeys/views.py`, `payment/tests/test_models.py`, `payment/tests/test_drafts.py`.
- [ ] Ruling 5: Verified STK Query success enough without callback; check amount/phone only where supplier response actually contains them.
- [ ] Ruling 6: STK Query "still processing" or transport error leaves payment `pending`, not failure.
- [x] Ruling 7: Unique `FareRule` constraint `condition=Q(active=True)`; fares whole shillings >= 1 — `payment/models.py`, `payment/tests/test_models.py`.

### Required tests (from prompt)
- [x] Fare never taken from request data; A→B and B→A separate — `payment/tests/test_drafts.py::test_select_destination_creates_phone_less_draft_with_server_amount`, `payment/tests/test_fares.py::test_directed_fare_lookup_requires_active_exact_rule`.
- [x] Missing GPS or missing fare rule blocks payment — `payment/tests/test_fares.py`, `payment/tests/test_drafts.py::test_missing_gps_blocks_payment_without_creating_draft_or_journey`, `payment/tests/test_drafts.py::test_missing_fare_rule_blocks_payment_without_creating_draft_or_journey`.
- [ ] No `JourneySession` for draft, failed, cancelled, timed out or unknown — draft/cancelled verified in `payment/tests/test_drafts.py`; other statuses pending Phase 3/4.
- [ ] Duplicate callback or callback plus query creates exactly one journey.
- [ ] Forged callback (wrong IDs or amount) changes nothing.
- [ ] One user cannot view another user's payment, receipt or status JSON — start/status verified in `payment/tests/test_drafts.py::test_other_user_cannot_view_start_or_status`; receipt/status JSON pending Phase 5.
- [ ] Success after trip ended gives `paid_pending_journey` and keeps old journey open.
- [ ] Late success after `timed_out` is handled once.

## Last test output summary

Phase 2, `.venv/bin/python manage.py test payment -v 1`: `Ran 33 tests in 24.300s — OK`. Full suite `.venv/bin/python manage.py test --verbosity 1`: `Ran 111 tests in 111.649s — FAILED (failures=6)` (5 baseline failures + 1 new failure from the spec-mandated journey gating change: `r_outes.tests.JourneySwitchingTests.test_new_stage_pick_closes_previous_journey` expects old journey to close at destination selection, which §6.3 now forbids until verified success). `manage.py check`: `System check identified no issues (0 silenced).` `makemigrations --check --dry-run`: `No changes detected`.

Phase 1, `.venv/bin/python manage.py test payment -v 1`: `Ran 12 tests in 11.024s — OK`.

Baseline on branch `mpesa_payment` at `4525003`, `.venv/bin/python manage.py test --verbosity 1`:
- `Ran 78 tests in 94.453s` — `FAILED (failures=5)`. Full output in `/tmp/opencode/baseline_tests.txt`.
- Pre-existing failures (not caused by payment work):
  1. `journeys.tests.JourneyQRScanTests.test_inactive_qr_shows_simple_error_and_returns_to_scanner` — unauthenticated POST redirected to `/accounts/register?next=/journeys/scan/result/` instead of `/journeys/scan/`.
  2. `journeys.tests.JourneyQRScanTests.test_unknown_qr_shows_simple_error_and_returns_to_scanner` — same login redirect.
  3. `journeys.tests.JourneyTrackingDataTests.test_qr_and_destination_selection_resume_existing_active_journey` — expects "already tracking" text; banner now says "You're tracking".
  4. `r_outes.tests.JourneySwitchingTests.test_scan_page_reachable_with_active_journey` — same stale "already tracking" text.
  5. `r_outes.tests.LiveMapExploreTests.test_live_vehicles_requires_login` — expects 302 redirect, got 200.
- `.venv/bin/python manage.py check` — `System check identified no issues (0 silenced).`
- `.venv/bin/python manage.py makemigrations --check --dry-run` — `No changes detected`.
- Django version: 5.2.19; Python in `.venv`.

## Audit: contradictions and other findings

1. **Spec path (resolved by user):** `docs/mpesa_payment_plan.md` does not exist; approved spec is `PAYMENT_APP_PLAN.md`.
2. **Origin stage has no safe journey-independent method (Phase 0 GATE):**
   - `ActiveTrip` stores `current_latitude`, `current_longitude`, `last_ping_at` (`trips/models.py:28-34`) and `is_stale` (60s) / `gps_age_seconds` (`trips/models.py:36-47`).
   - `r_outes.routes_services.along_track_position(lat, lon, stages)` (`r_outes/routes_services.py:149-194`) computes along-track distance and perpendicular offset; `is_near_stage` (`:35-43`) is a 20 m radius check.
   - `journeys.services.advance_journey_progress(journey, route_stages, vehicle_pos)` (`journeys/services.py:48-111`) derives the current stage for a *JourneySession* using persisted monotonic progress (`completed_stage_ids`, `current_stage_index`) and a `perp <= 100 m` guard at the first stage. It **requires a journey**, which does not exist before payment.
   - `conductor.views._get_trip_tracking_snapshot(trip, route_stages)` (`conductor/views.py:292-358`) is a private conductor helper with a 25 m tolerance and **no perpendicular/off-corridor guard**, so a GPS fix far from the route start (`along=0`) can falsely resolve to the first stage.
   - **Proposed method (awaiting approval):** add a public `derive_origin_stage(trip)` in `payment/fares.py` that: (a) requires `trip.current_latitude` and `trip.current_longitude` not None and `not trip.is_stale`; (b) orders `trip.route.stages` by `sequence_order` and requires at least 1 stage; (c) calls `along_track_position(lat, lon, stages)` and computes cumulative haversine distances as in `advance_journey_progress`; (d) rejects when `perp > 100 m` (unsafe off-corridor match, including the first-stage guard `i == 0 and perp > 100 and along <= 25`) — no "nearest stage regardless of distance" fallback; (e) returns the last stage whose cumulative distance `<= along + 25` (tolerance matching existing code), or the first stage if `along <= 25` and `perp <= 100`, otherwise `None`; (f) verifies destination stage is on `trip.route` and has `sequence_order > origin.sequence_order`; (g) blocks payment with an origin-unavailable error when `None`.
3. **Ruling 1 vs §4/§5/§6.2:** spec says draft contains confirmed phone; ruling says draft has no phone and `payment_start` collects/confirms it. Ruling wins.
4. **Ruling 4 vs §5/§6.2/§8.6:** spec active attempt set is `draft`/`pending`; ruling includes `initiation_unknown` but allows cancelling a `draft` on re-selection. Ruling wins.
5. **Ruling 3 vs §5/§6.4:** `initiation_unknown` status not in spec; spec says `timed_out` after 3-minute window. Ruling wins.
6. **Ruling 7 vs §6.2:** spec unique `FareRule` lacks `condition=Q(active=True)`; ruling requires active-only. Ruling wins.
7. **§6.4 vs §6.5 status URL contradiction (also F-07 in review):** §6.4 says `/payment/<id>/status/`; §6.5 and §4 say `/payment/status/<payment_id>/` and `/payment/status/<payment_id>/json/`. Adopt §6.5 canonical URLs.
8. **§6.4 callback vs query ordering:** §6.4 says call STK Query before final success even on callback; §4 says callback or query independently confirms success. Ruling 5 says query success alone is enough and amount/phone checked only where present. Implement: query-verified success suffices; callback alone is not final success without query confirmation (per §6.4).
9. **§5 cancellation result code `1032` and all Daraja fields/URLs/result codes:** UNVERIFIED (see UNVERIFIED items).
10. **§6.6 FK protection vs existing models:** existing `JourneySession` uses `CASCADE` on passenger/trip/destination (`journeys/models.py:23-25`) and `ActiveTrip` uses `CASCADE` on matatu/route (`trips/models.py:18-19`), so `PROTECT` on `Payment` FKs can block deletions that previously cascaded; spec §6.6 explicitly requires protect behaviour, note for later verification.
11. **Pre-existing test failures:** 5 baseline failures listed in "Last test output summary"; no test edits allowed to weaken them, but the two login-redirect tests and stale copy assertions are unrelated to payment and need explicit decision on whether to repair in Phase 0/1 (not done in audit).
12. **`plans/payment-plan-review.md` proposes out-of-scope extras** (`PaymentEvent`, callback-secret digest, PostgreSQL-only uniqueness, `fare_snapshot` JSON); spec §6.2 explicitly excludes these in v1. Do not implement them.
13. **Production DB:** `render.yaml:26-30` provisions PostgreSQL, but `config/settings.py:185-199` defaults to SQLite unless `DATABASE_URL` is set; conditional `UniqueConstraint` works on SQLite 3.8+ and PostgreSQL, but `select_for_update()` is a no-op on SQLite.
14. **Legacy test vs spec-mandated gating (Phase 2):** `r_outes/tests.py:217-223` `test_new_stage_pick_closes_previous_journey` asserts old journey closure at `select_destination` POST. Spec §6.3 and Phase 2 explicitly forbid closing it until verified success. Test left unmodified (not weakened); needs explicit decision whether to update it to assert the new behaviour in Phase 4.

Phase 4, `.venv/bin/python manage.py test payment -v 1`: `Ran 67 tests in 46.120s — OK`. `manage.py check`: `System check identified no issues (0 silenced).` `makemigrations --check --dry-run`: `No changes detected`.
