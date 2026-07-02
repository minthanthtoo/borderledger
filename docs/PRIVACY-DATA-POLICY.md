# Privacy And Data Policy Draft

Status date: 2026-06-24

This is an operator-facing draft for pilot and legal review. It is not jurisdiction-specific legal advice.

## Product Boundary

BorderLedger is back-office recordkeeping software. It records exchange desk operations, rates, ledger entries, balances, partner positions, reports, exports, backups, audit events, and Telegram operator identifiers.

BorderLedger does not hold customer funds, execute payments, broker trades, match customers, provide escrow, or provide remittance instructions.

## Data Stored

The bot may store:

- Telegram user IDs for admins and staff.
- Operator-entered customer labels.
- Transaction amounts, currencies, rates, status, partner labels, notes, and timestamps.
- Public tracking tokens for customer-safe status checks.
- Screenshot hashes for duplicate detection, not original screenshot files.
- Account, partner, movement, report, audit, backup, export, and billing status records.

## Data Not Intended For Storage

Operators should not store:

- Full legal identity documents.
- Bank passwords, OTPs, seed phrases, private keys, or wallet recovery phrases.
- Customer KYC files unless a separate reviewed policy exists.
- Payment instructions that could make the service appear to execute or direct remittances.

## Access Model

Access is controlled by Telegram user IDs configured as admins or staff. Operators are responsible for staff onboarding, offboarding, and reviewing who has access.

Public `/track TOKEN` status is token-based and customer-safe. It does not expose internal transaction references, customer labels, rate keys, P&L, notes, partner names, or audit history.

## Retention

Default pilot retention:

- Ledger and audit records: retained unless the operator requests deletion/export as part of offboarding.
- Local backups: retained according to `BACKUP_RETENTION_DAYS`.
- CSV exports: operator-managed; remove old exports manually unless a managed retention process exists.

Paid deployment must define retention by jurisdiction and customer contract.

## Backups

Local backups are supported. Paid SaaS requires off-host encrypted backups, backup freshness monitoring, and documented restore tests.

## Telemetry

Recommended paid policy: metadata-only telemetry.

Allowed telemetry:

- Instance health.
- Backup freshness.
- Schema version.
- Command/error counts without transaction content.
- Billing status.

Do not collect transaction amounts, customer labels, notes, screenshot hashes, partner names, or audit payloads into central telemetry unless explicitly contracted.

## Operator Responsibilities

Operators remain responsible for licensing, compliance, customer checks, AML/KYC obligations, tax/reporting duties, settlement actions, staff permissions, and record accuracy.
