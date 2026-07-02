# Code And Telegram UX Review

Status date: 2026-06-11

## Current Strengths

- The product boundary is clear: records-only, no custody, no payment execution.
- Telegram commands now cover the daily operating loop: setup, rate, new transaction, settle/cancel/dispute, report, alerts, backup/export.
- Audit writes are transaction-safe for core mutations.
- Backups, restore drill, CSV export, and integrity checks exist before pilot data.
- Tests now cover a fake-day rehearsal.
- Corrections now have an audited cancel-and-replace workflow.
- Partner balances now use currency-specific partner subaccounts.
- Screenshot duplicate detection can hash uploaded image attachments.
- Customer-safe `/track TOKEN` exists, so public status no longer needs internal refs.
- `/alerts` now checks stale transactions, partner backlog, duplicate screenshots, and duplicate active transaction details.
- Closed transaction states are protected: settled, cancelled, and disputed records cannot be moved into another closed state.
- Schema v6 adds a versioned migration ledger, SQLite `CHECK` constraints, and sequence-backed transaction refs.
- Docker/Compose packaging, DB healthcheck, and env-based billing suspension guard exist for managed-instance rehearsal.
- Backups now write sidecar manifests and support local retention pruning.
- `OPS_CHAT_ID` can receive startup and error notifications.
- `/start` and `/menu` now show a compact role-aware menu with a persistent Telegram keyboard.
- Frequent staff actions have short aliases: `/deal`, `/done`, `/today`, and `/risk`.
- Transaction messages now carry inline staff buttons for settle, status refresh, cancel, and dispute; cancel and dispute require confirmation.
- `/newtxn` without arguments now starts guided transaction entry, while full `key=value` commands still work for fast operators.

## Main Code Risks

1. **Schema constraints now exist, but migration rollout is still local.**
   SQLite now rejects core invalid states, but managed SaaS still needs deploy-time migration orchestration across many single-tenant DBs.

2. **Correction workflow is cancel-and-replace only.**
   This is auditable and safe for pilot, but operators may eventually need richer field-level correction notes and replacement links in reports.

3. **Public tracking tokens are available but not branded.**
   `/track TOKEN` is safe enough for pilot, but customer-facing copy is still plain and not localized.

4. **Deployment skeleton exists, but production operations are still thin.**
   Docker packaging, healthcheck, startup/error notifications, and local backup retention exist. Managed SaaS still needs provisioning automation, secrets management, off-host backups, monitoring, and migration rollout reporting.

## Telegram UX Issues

1. **Corrections still require long key=value commands.**
   Transaction creation now has guided prompts, but correcting a bad record still requires `/correct TXN... customer=... amount=...`.

2. **Guided transaction entry is linear.**
   It is good enough for pilot use, but it does not yet let staff jump back to edit one field before confirmation.

3. **Role onboarding is basic but improved.**
   `/whoami` and access-denied messages now show the Telegram user ID to add to `ADMIN_USER_IDS` or `STAFF_USER_IDS`.

4. **Daily close summary push is optional.**
   Scheduled report, alert, and backup hooks exist, but they require `OPS_CHAT_ID` and the Telegram job-queue runtime extra.

5. **Customer-facing status is safe but plain.**
   `/track TOKEN` avoids internal refs, but copy is still not localized or branded.

## Recommended Next Improvements

1. Add guided correction flow for bad records.
2. Add back/edit buttons to guided transaction entry.
3. Exercise scheduled backup, alert, and end-of-day report with a live Telegram job queue.
4. Add deployment-time migration orchestration across all managed operator instances.
5. Add richer correction links in `/report`.
6. Localize customer-facing `/track` and `/terms` responses.
7. Add off-host backups, external monitoring, and secrets management.
