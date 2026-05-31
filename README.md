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
- `/status TXN-20260531-001` - show a transaction status.

Staff:

- `/newtxn customer=A amount=1000 currency=thb rate=market partner=Desk1 note=...` - record a pending deal.
- `/pending` - list pending transactions.
- `/settle TXN-20260531-001` - confirm settlement and post movements to balances.
- `/balance` - show confirmed balances and pending exposure.
- `/partner Desk1` - create or show a partner.

Admin:

- `/setrate market buy=125 sell=127 note=Yangon desk quote` - manual rate update.
- `/account name=THB Cash type=cash currency=THB` - create an account.
- `/adjust account=1 amount=1000 currency=THB note=Opening balance` - audited manual balance adjustment.
- `/audit 10` - show recent audit entries.

Supported rate keys: `reference`, `cbm`, `bank`, `market`.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`:

```bash
TELEGRAM_BOT_TOKEN=123:abc
ADMIN_USER_IDS=111111,222222
STAFF_USER_IDS=333333,444444
DB_FILE=data/ledger.db
```

Run:

```bash
python3 -m src.bot
```

## Test

```bash
python3 -m unittest discover -s tests
```
