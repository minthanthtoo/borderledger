# Plan Critique

Status date: 2026-06-11

## What Is Strong

- The product wedge is right: start from Telegram-first records and settlement visibility, not payment execution.
- The records-only/no-custody boundary is correct for the regulatory context.
- Managed single-tenant is the right default for trust, support, and future cross-operator confirmation.
- The phase gates are proof-oriented, which is better than shipping feature lists.

## What Was Weak

1. **The plan underweighted payment collection.**
   Billing is not a Phase C implementation detail. It is a product-market risk because the target customers are exactly the operators with banking friction. D1 needs direct customer validation before assuming $99/month is collectible.

2. **The plan treated export/backup as Phase B, but trust needs it before real pilot data.**
   If a design partner puts real books into the bot, data portability and backup are not optional. They are part of the adoption promise.

3. **The plan delayed integrity hardening too far.**
   Financial records need hard invariants early. Application-level validation is not enough once operators start relying on balances.

4. **The plan did not define a safe customer status model.**
   Sequential transaction refs make public `/status` unsafe. Customer status needs unguessable tokens or staff-only access.

5. **The plan does not yet specify daily operating rituals.**
   A good ledger becomes a habit through morning rate setup, per-deal entry, settlement sweep, end-of-day report, and unresolved alert review. These rituals should drive UX more than abstract modules.

6. **The moat is plausible but later than it sounds.**
   Cross-operator confirmation requires trust, adoption on both sides of a corridor, identity, dispute handling, and legal framing. It should stay Phase E, not influence early complexity.

## Updated Execution Rule

Before a live design-partner pilot, the local product must have:

- guided setup
- daily report and P&L
- partner owe labels
- staff-only transaction status
- audit-atomic mutations
- backup and CSV export
- basic reconciliation alerts
- a records-only terms stub

Before paid managed deployment, it must additionally have:

- legal-reviewed terms and privacy policy
- resolved billing collection path
- restore drill
- deployment runbook
- dependency/security baseline
- support runbook
