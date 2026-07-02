# Agent Evaluation Loop

Status date: 2026-06-24

## Review Team

- Correctness/security reviewer: ledger accounting, transaction writes, callbacks, role/billing gates.
- Telegram UX reviewer: operator flow, local desk usage, customer-facing copy, button ergonomics.
- Paid SaaS reviewer: billing, legal/compliance, deployment, backups, support, GTM readiness.
- Reliability reviewer: missing handler-level tests, operational tests, migration tests, failure modes.

## Fixes Applied From This Loop

1. Partner transactions no longer double-count receive-currency outflow.
   If a partner fulfills payout, exposure/balance is recorded against the partner account instead of both partner and generic payout clearing.

2. Core ledger write functions now roll back on failed top-level writes.
   This prevents partial uncommitted rows from being committed by a later successful command on the shared SQLite connection.

3. Guided `/newtxn` now re-checks staff role and billing write access at final confirmation.
   A suspended account or removed staff member cannot finish a previously opened guided session.

4. Inline transaction buttons now require confirmation for `Done`/settle.
   Cancel and dispute already required confirmation.

5. Public `/track` output now uses customer-safe status labels.
   Internal statuses such as `pending`, `settled`, and `disputed` are mapped to `Waiting`, `Completed`, `Cancelled`, and `Under review`.

6. Transaction creation copy now leads with button actions.
   Command strings remain as fallback, but operators are directed to use inline buttons.

7. `paid` is now an explicit open transaction state.
   It means customer payment observed, settlement still pending. Movements remain expected until final settlement.

8. Additional write paths now roll back on failure.
   Account creation, partner creation, rate updates, rate seeding, and manual adjustments have rollback guards.

9. Handler-level tests now cover callback actions and guided `/newtxn`.
   Fake Telegram objects exercise the high-risk runtime paths without network calls.

## Remaining High-Priority Backlog

1. Add button-led wizard improvements.
   Currency, rate, partner, confirmation, and discard should become buttons. Amount can remain text input.

2. Add guided correction flow.
   `/correct` still requires long `key=value` input and should become guided before non-technical operators use it daily.

3. Add off-host encrypted backups.
   Current backup/restore is local-only and not enough for paid SaaS.

4. Add managed-tenant operations.
   Needed pieces: tenant registry, provisioning script, per-tenant secrets, migration runner across instances, backup freshness status, and health dashboard.

5. Convert legal/compliance docs from stubs to paid-customer documents.
   Required: terms, privacy policy, retention policy, backup policy, no-custody statement, support limits, and jurisdiction review.

6. Add public `/track` abuse protection.
   Unguessable tokens help, but a paid deployment still needs rate limiting or abuse monitoring.

## Paid SaaS Verdict

The product is pilot-ready but not broadly paid-SaaS-ready.

Charge only after:

- legal/customer documents are reviewed,
- off-host backups are running,
- managed deployment/provisioning exists,
- billing/reinstatement operations are auditable,
- support and incident response are defined,
- at least one real operator completes a two-week paid-readiness pilot.
