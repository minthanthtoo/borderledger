# Settlement Ledger for Cross-Border Exchange Operators

Telegram-first back-office ledger for Myanmar kyat and Thai baht exchange operators.

The bot records rates, deals, settlement status, balances, and audit history. It does not broker trades, match users, hold funds, execute payments, collect payment details, or provide remittance instructions.

## Why Rates Are Source-Labeled

MMK/THB has multiple visible rates in practice:

- Official reference / converter rates can be around the Central Bank reference cross rate.
- CBM market trading rates can be substantially higher.
- Bank cash-counter rates can differ again.
- Ground-market/manual quotes may diverge from all published rates.

Because of that, the bot never presents one rate as the single true rate. Every quote includes:

- source
- buy and sell values when available
- timestamp
- short disclaimer

See [docs/ground-situation.md](docs/ground-situation.md) for the initial market notes.
See [docs/TERMS.md](docs/TERMS.md) for the current records-only terms stub.

## Commands

Public:

- `/start` - show help.
- `/rate` - show all configured THB/MMK rates.
- `/official` - show official/reference rates.
- `/bank` - show bank/cash rates.
- `/market` - show admin-maintained market quote.
- `/calc 1000 thb` - convert THB to MMK using the default market rate.
- `/calc 100000 mmk bank` - convert MMK to THB using bank rate.
- `/quote 1000 thb bank` - alias for conversion quote.
- `/track TOKEN` - customer-safe transaction status using an unguessable token.
- `/terms` - show the records-only/no-custody terms stub.
- `/whoami` - show your Telegram user ID and current role.
- `/menu` - show a role-aware command menu.

Staff:

- `/setup` - show onboarding checklist.
- `/status TXN-20260531-001` - show a transaction status.
- `/newtxn customer=A amount=1000 currency=thb rate=market partner=Desk1 note=...` - record a pending deal.
- `/deal` - alias for `/newtxn`.
- `/pending` - list pending transactions.
- `/settle TXN-20260531-001` - confirm settlement and post movements to balances.
- `/done TXN-20260531-001` - alias for `/settle`.
- `/cancel TXN-20260531-001` - cancel a transaction and remove expected movements from exposure.
- `/void TXN-20260531-001` - alias for cancel.
- `/dispute TXN-20260531-001` - mark a transaction disputed and remove expected movements from exposure.
- `/correct TXN-20260531-001 customer=A amount=1000 currency=thb rate=market` - cancel and replace a bad transaction.
- `/balance` - show confirmed balances and pending exposure.
- `/report` - today's deals, balances, partner positions, and costed P&L.
- `/today` - alias for `/report`.
- `/alerts` - show stale-pending, partner backlog, duplicate screenshot, and duplicate transaction alerts.
- `/risk` - alias for `/alerts`.
- `/billing` - show billing status and whether new ledger writes are allowed.
- `/partner Desk1` - create or show a partner.

Admin:

- `/setrate market buy=125 sell=127 note=Yangon desk quote` - manual rate update.
- `/account name=THB Cash type=cash currency=THB` - create an account.
- `/adjust account=1 amount=1000 currency=THB note=Opening balance` - audited manual balance adjustment.
- `/backup` - write a SQLite backup.
- `/restore_drill` - create a backup and verify it can be read.
- `/export` - write CSV exports for core tables.
- `/doctor` - run integrity checks.
- `/audit 10` - show recent audit entries.
- `/setup seed` - create default THB/MMK/USDT operating accounts.

Supported rate keys: `reference`, `cbm`, `bank`, `market`.

For P&L, staff can include `cost_rate=` on `/newtxn`. Example:

```text
/newtxn customer=A amount=1000 currency=thb rate=market cost_rate=127 note=VIP desk
```

For THB -> MMK, P&L is estimated as `(cost_rate - customer_rate) * THB amount`, reported in MMK. Deals without `cost_rate=` are excluded from P&L totals.

For duplicate screenshot checks, staff can either pass `screenshot_hash=...` or attach an image to `/newtxn` or `/correct`; attached image files are hashed locally before the transaction is recorded.

Each new transaction gets a public tracking token. Staff see it in `/newtxn` and `/status` output, and customers can check sanitized status with `/track TOKEN`.

For staff, `/newtxn` without arguments starts guided transaction entry. Power users can still paste the full `key=value` command. `/newtxn`, `/status`, and `/pending` also attach inline transaction buttons. Operators can settle, refresh status, cancel, or dispute without copying the transaction ref; cancel and dispute require a confirmation tap.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`:

```bash
TELEGRAM_BOT_TOKEN=<telegram-bot-token>
ADMIN_USER_IDS=<admin-telegram-id>
STAFF_USER_IDS=<staff-telegram-id>
DB_FILE=data/ledger.db
ALERT_PENDING_HOURS=24
OPS_CHAT_ID=
DAILY_REPORT_TIME=
ALERT_PUSH_INTERVAL_MINUTES=0
BACKUP_PUSH_INTERVAL_HOURS=0
BACKUP_RETENTION_DAYS=30
BACKUP_MAX_AGE_HOURS=0
BACKUP_DIR=data/backups
REMOTE_BACKUP_DIR=
EXPORT_DIR=data/exports
BILLING_STATUS=trial
BILLING_PLAN=operator
BILLING_PERIOD_END=
```

Optional scheduled ops pushes use `OPS_CHAT_ID`. Set `DAILY_REPORT_TIME=17:30`
for a daily close report, `ALERT_PUSH_INTERVAL_MINUTES=30` for repeated alert
checks, and `BACKUP_PUSH_INTERVAL_HOURS=24` for scheduled local backups.
Scheduled jobs require the `python-telegram-bot` job queue extra at runtime.
Backups write a `.json` manifest next to each SQLite backup and prune local
backup files older than `BACKUP_RETENTION_DAYS`. Set `REMOTE_BACKUP_DIR` to a
mounted encrypted remote backup path to mirror each `.db` and manifest after a
successful backup.
Set `BACKUP_MAX_AGE_HOURS=26` in managed deployments to make healthcheck fail
when local or configured remote backups are stale.

If `OPS_CHAT_ID` is set, the bot sends startup and error notifications there.

Run:

```bash
python3 -m src.bot
```

Healthcheck:

```bash
python3 -m src.healthcheck
```

Docker:

```bash
docker build -t borderledger-bot .
docker run --env-file .env -v borderledger-data:/data borderledger-bot
```

Compose:

```bash
docker compose up -d --build
```

Set `BILLING_STATUS=suspended` to block new ledger writes while leaving read,
backup, export, and audit access available.

See [docs/BILLING-COLLECTION.md](docs/BILLING-COLLECTION.md) for the manual
USDT/annual-prepay billing workflow.

## Test

```bash
python3 -m unittest discover -s tests
```

## Production Evidence

This project is a records-only operations ledger, not a payment processor. It is designed to make operator actions inspectable and recoverable.

Verification command used for the current prep pass:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests
```

Current test coverage focuses on:

- database schema and migrations
- transaction reference sequencing
- ledger state transitions
- write rollback behavior
- billing gates
- bot command formatting and callbacks
- backup/export/restore health checks
- media duplicate detection
- reconciliation and integrity checks

Docker:

```bash
docker build -t borderledger-bot .
docker run --env-file .env -v borderledger-data:/data borderledger-bot
```

Compose:

```bash
docker compose up -d --build
```

Migration strategy:

- SQLite schema changes are versioned through `schema_meta` and `schema_migrations`.
- The migration suite verifies legacy data preservation, foreign-key integrity, and sequence continuity.
- Transaction references use a per-day sequence table so concurrent writers do not reuse refs.

Failure-case strategy:

- Ledger writes are tested around rollback behavior so partial writes do not silently leave inconsistent records.
- Audit entries are used for operator-visible history.
- Backups, restore drills, exports, and integrity checks are part of the operator workflow.

Secret policy:

- Real Telegram tokens, admin IDs, staff IDs, and chat IDs belong only in a local `.env`.
- `.env` is ignored by git.
- `.env.example` documents required variables with safe placeholders only.

Known limitations:

- The MVP uses SQLite, which is appropriate for a small operator workflow but not a high-scale SaaS backend.
- Telegram is the primary interface; this is not an HTTP API or NestJS service.
- It records operational state only. It does not hold funds, execute payments, match users, or provide remittance instructions.
