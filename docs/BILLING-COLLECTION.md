# Billing Collection Runbook

Status date: 2026-06-14

This product sells records software, not payment execution. Billing must stay
outside the ledger bot. The bot can show status and block new ledger writes when
an operator is suspended, but it must not move money or provide remittance
instructions.

## Recommended v1 Collection Method

Use annual or quarterly prepay, collected manually.

- Primary: USDT invoice, paid outside the bot.
- Fallback: collect from the Thailand/Singapore side of the operator.
- Avoid monthly card billing for the first 10 customers; it adds failure modes
  before the product has proven retention.

## Invoice Process

1. Agree plan and term with operator.
2. Send invoice outside Telegram bot operations chat.
3. Confirm payment outside the product.
4. Set instance billing environment:

```bash
BILLING_STATUS=active
BILLING_PLAN=operator
BILLING_PERIOD_END=2027-06-30
```

5. Restart the instance.
6. Confirm `/billing` shows `active`.
7. Store invoice/payment evidence outside the operator ledger database.

## Audited Status Change

For managed tenants, update billing state with:

```bash
python scripts/change_billing_status.py \
  --tenant-dir tenants/desk-a \
  --status active \
  --actor min \
  --reason "USDT annual prepay received" \
  --period-end 2027-06-24
```

The script updates the tenant `.env` and appends a JSONL event to
`billing_events.jsonl`. Restart the tenant bot after changing `.env`.

## Grace And Suspension

Use these states:

- `trial` - pilot, writes allowed.
- `active` - paid, writes allowed.
- `overdue` - grace period, writes allowed.
- `suspended` - new ledger writes blocked.

Suspension must still allow:

- `/billing`
- `/status`
- `/track`
- `/report`
- `/balance`
- `/backup`
- `/restore_drill`
- `/export`
- `/audit`

Reason: the data belongs to the operator. Billing enforcement must not trap
their records.

## First 10 Customer Policy

Use one plan: `$99/month Operator`, preferably billed annually or quarterly.
Do not introduce tiers until usage data shows real segmentation.

For pilots, write the commercial promise plainly:

- free during pilot
- conversion price agreed before paid phase
- no custody, no payment execution
- operator can export data any time
