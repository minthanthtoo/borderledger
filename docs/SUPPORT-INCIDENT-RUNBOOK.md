# Support And Incident Runbook

Status date: 2026-06-24

## Support Channels

Pilot:

- One Telegram support chat with the operator owner.
- Founder/operator support only.
- No formal SLA.

Paid v1:

- Dedicated support Telegram or email.
- Published support hours.
- Emergency path for bot-down, backup failure, or data integrity issue.

## Severity Levels

P0 - Data loss, wrong balances, bot cannot start, or restore failure.

Response target: immediate during support hours. Pause affected tenant writes until resolved.

P1 - Transaction creation/settlement broken, billing suspension wrong, backup stale over 26 hours.

Response target: same business day.

P2 - UX issue, report formatting, partner/account setup issue, non-critical export issue.

Response target: next support cycle.

## Incident Steps

1. Record tenant, time, reporter, symptom, and recent commands.
2. Stop or pause writes if data integrity is at risk.
3. Run healthcheck.
4. Run `/doctor`.
5. Check latest backup and restore drill.
6. Export audit log around the incident window.
7. Reproduce on a copy of the database if possible.
8. Fix or restore.
9. Write incident summary.
10. Add regression test if the incident was caused by code.

## Data Integrity Incident

For wrong balances or settlement status:

- Do not edit SQLite manually in production.
- Preserve a backup before any correction.
- Use audited commands where possible.
- If direct repair is unavoidable, document SQL, actor, reason, before/after rows, and add an audit note.

## Churn-Save Playbook

If an operator stops using the bot:

- Ask which daily step caused friction.
- Review whether `/newtxn`, `/pending`, `/report`, or `/alerts` delivered value.
- Offer data export.
- Identify whether the issue is UX, trust, billing, speed, legal concern, or no real need.

## Support Limits

BorderLedger support does not:

- Give legal, AML, tax, licensing, or banking advice.
- Execute settlement.
- Verify customer identities.
- Recover funds.
- Act as escrow.
- Tell operators which counterparties to trade with.
