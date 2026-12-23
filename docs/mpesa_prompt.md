# Task: implement the Matatu254 `payment` app (M-Pesa STK Push)

The spec is `docs/mpesa_payment_plan.md`. Read the whole file before doing anything else.

## Skills (load each with the `skill` tool before the work it covers)
- `using-superpowers`: at the start.
- `writing-plans`: to turn the spec into small tasks. The spec is already approved, so do not brainstorm or redesign it.
- `executing-plans`: to work through the tasks with checkpoints.
- `test-driven-development`: for every behaviour change.
- `systematic-debugging`: for any failing test or unexpected behaviour.
- `verification-before-completion`: before saying anything is done or passing.
- `requesting-code-review`: after phases 3, 4 and 6.

If a skill does not load, stop and tell me. Do not imitate it from memory.

## Rules against guessing
1. Before using any model, field, function, URL name, template or setting, open the file and confirm it exists. The line numbers in the spec may be stale.
2. If the code and the spec disagree, stop and show me both.
3. Do not invent Daraja field names, URLs, result codes or behaviour. Check them against official Safaricom Daraja documentation. If you cannot access it, ask me to paste the relevant page. Mark anything unconfirmed as UNVERIFIED in the progress file.
4. Do not add features, dependencies or refactors that the spec does not ask for.
5. Never claim a command passed unless you ran it in this session and read its output.
6. Never commit secrets. Read them from environment variables and document the names in `.env.example`. Do not print tokens, passkeys or full phone numbers in logs.

## Rules against forgetting
- Keep `docs/mpesa_progress.md`. It holds: a checklist with one line per requirement in the spec (cite the section) and per ruling below, the current phase and task, decisions, UNVERIFIED items, and the last test output summary.
- Update it after every task.
- At the start of every session, and after any context compaction, re-read the spec, this prompt and the progress file before editing code. Save this prompt as `docs/mpesa_prompt.md` so you can re-read it.

## Rulings (these override the spec where it is inconsistent)
1. `select_destination` creates a `draft` with no phone number (`phone_number` is `blank=True`). `payment_start` collects and confirms the phone, saves it on the draft, then sends the STK Push.
2. The model is `Payment`. Where the spec says `PaymentAttempt`, it means `Payment`.
3. Add `initiation_unknown` to the status choices. A definite rejection is `failed`. A timeout or lost response after the request may have been sent is `initiation_unknown`; it blocks a new attempt until `expires_at` (3 minutes), then becomes `timed_out` with a note that it was never verified. Show it in admin for manual checking.
4. The "one active attempt" constraint covers `draft`, `pending` and `initiation_unknown`. A `draft` has sent nothing, so choosing a destination again cancels the old draft and creates a new one. Only `pending` and `initiation_unknown` block.
5. A verified STK Query success is enough even if the callback never arrives. Check amount and phone only where the supplier response actually contains them (failure callbacks carry no metadata; confirm what the query returns).
6. An STK Query answer meaning "still processing", or a transport error, leaves the payment `pending`. It is not a failure.
7. The unique FareRule constraint applies only to active rules (`condition=Q(active=True)`). Fares must be whole shillings, at least 1.

## Phases
Stop at the end of each phase, report what changed with test output, and wait for my "continue".

0. **Audit, no code.** Create branch `mpesa_payment` from `master` at `4525003` (stop if the commit is missing or the tree is dirty). Verify every file, symbol and behaviour the spec cites. Run the existing tests and record the baseline. Find how the current or nearest route stage is calculated today; if no safe method exists, propose one and wait. Write the task plan and progress file. List any other contradictions you find.
1. **Models:** app, `FareRule`, `Payment`, constraints, migrations, read-only Payment admin, editable FareRule admin.
2. **Fare and phone:** origin derivation, directed fare lookup, Kenyan phone normalisation, draft creation, `select_destination` hook. The previous journey must stay open here.
3. **Daraja client:** token caching, STK Push, STK Query, typed errors, settings. All HTTP mocked in tests.
4. **Callback and confirmation:** idempotent transitions, atomic journey creation, closing the old journey, `paid_pending_journey`, late success.
5. **Passenger UI:** confirm, status and polling, receipt, history, links, `sw.js`.
6. **Reconciliation command and final check:** run the full test suite, `manage.py check`, and `makemigrations --check --dry-run`. Go through the progress checklist line by line and give the file and test that prove each item.

## Tests that must exist
- Fare is never taken from request data; A to B and B to A are separate.
- Missing GPS or missing fare rule blocks payment.
- No `JourneySession` for draft, failed, cancelled, timed out or unknown.
- A duplicate callback, or callback plus query, creates exactly one journey.
- A forged callback (wrong IDs or amount) changes nothing.
- One user cannot view another user's payment, receipt or status JSON.
- Success after the trip has ended gives `paid_pending_journey` and keeps the old journey open.
- Late success after `timed_out` is handled once.

## Do not
Push, merge, use production Daraja credentials, send a real STK Push, delete data, or weaken a test to make it pass. A sandbox call needs my go-ahead.
