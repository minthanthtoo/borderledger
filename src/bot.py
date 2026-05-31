from __future__ import annotations

from decimal import Decimal
import logging
import os

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

from . import audit
from .balances import account_balances, pending_exposure
from .config import admin_user_ids, db_file, load_dotenv, rate_stale_hours, rates_file, staff_user_ids
from .db import Database
from .formatting import DISCLAIMER, format_decimal, format_quote, format_rate_list
from .ledger import create_transaction, get_transaction, list_transactions, manual_adjust, quote_transaction, transition
from .parsing import parse_key_values
from .partners import create_account, create_partner, find_partner, list_accounts, list_partners
from .rates import DEFAULT_RATE_KEY, RATE_KEYS, RateStore, convert, parse_decimal, parse_signed_decimal, rate_for_direction


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
LOGGER = logging.getLogger(__name__)


HELP = """MMK/THB exchange-rate info

/rate - all rates
/market - admin-maintained market quote
/bank - bank/cash quote
/official - reference and CBM rates
/calc 1000 thb - convert using market rate
/calc 100000 mmk bank - convert using bank rate
/quote 1000 thb [market|bank|cbm|reference] - quote a conversion
/status TXN-YYYYMMDD-001 - transaction status

Staff:
/newtxn customer=A amount=1000 currency=thb rate=market partner=Desk1 note=...
/pending - pending transactions
/settle TXN-YYYYMMDD-001 - mark settled
/balance - confirmed balances
/partner Desk1 - create/list partners

Admin:
/account name=THB Cash type=cash currency=THB
/adjust account=1 amount=1000 currency=THB note=Opening balance
/audit 10 - recent audit log

Records only. No custody or payment execution."""


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(HELP)


async def rate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    store: RateStore = context.application.bot_data["rate_store"]
    await update.effective_message.reply_text(format_rate_list(store.load(), context.application.bot_data["rate_stale_hours"]))


async def official(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    store: RateStore = context.application.bot_data["rate_store"]
    quotes = store.load()
    text = "\n\n".join(format_quote(quotes[key], context.application.bot_data["rate_stale_hours"]) for key in ("cbm", "reference") if key in quotes)
    await update.effective_message.reply_text(f"{text}\n\n{DISCLAIMER}")


async def bank(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply_one_quote(update, context, "bank")


async def market(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await reply_one_quote(update, context, "market")


async def calc(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if len(context.args) < 2:
        await update.effective_message.reply_text("Usage: /calc 1000 thb [market|bank|cbm|reference]")
        return

    try:
        amount = parse_decimal(context.args[0])
        currency = context.args[1].lower()
        rate_key = context.args[2].lower() if len(context.args) >= 3 else DEFAULT_RATE_KEY
        if rate_key not in RATE_KEYS:
            raise ValueError(f"Rate key must be one of: {', '.join(RATE_KEYS)}")

        store: RateStore = context.application.bot_data["rate_store"]
        quote = store.load()[rate_key]
        converted, target_currency = convert(amount, currency, quote)
        used_rate = rate_for_direction(currency, quote)
    except (KeyError, ValueError) as exc:
        await update.effective_message.reply_text(str(exc))
        return

    await update.effective_message.reply_text(
        f"{format_decimal(amount)} {currency.upper()} = {format_decimal(converted)} {target_currency}\n"
        f"Rate: {quote.key} at {format_decimal(used_rate)} MMK / THB\n"
        f"{DISCLAIMER}"
    )


async def quote(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await calc(update, context)


async def setrate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    admins: set[int] = context.application.bot_data["admin_user_ids"]
    if user is None or user.id not in admins:
        await update.effective_message.reply_text("Admin only.")
        return

    if not context.args:
        await update.effective_message.reply_text("Usage: /setrate market buy=125 sell=127 note=Desk quote")
        return

    key = context.args[0].lower()
    values = parse_key_values(context.args[1:])
    try:
        quote = context.application.bot_data["rate_store"].update(
            key=key,
            buy=parse_optional_decimal(values.get("buy")),
            sell=parse_optional_decimal(values.get("sell")),
            source=f"Admin user {user.id}",
            note=values.get("note", ""),
            actor_id=user.id,
        )
    except ValueError as exc:
        await update.effective_message.reply_text(str(exc))
        return

    await update.effective_message.reply_text(f"Updated:\n\n{format_quote(quote)}")


async def reply_one_quote(update: Update, context: ContextTypes.DEFAULT_TYPE, key: str) -> None:
    store: RateStore = context.application.bot_data["rate_store"]
    quote = store.load()[key]
    await update.effective_message.reply_text(
        f"{format_quote(quote, context.application.bot_data['rate_stale_hours'])}\n\n{DISCLAIMER}"
    )


async def newtxn(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text("Staff only.")
        return
    values = parse_key_values(context.args)
    try:
        customer = require_value(values, "customer")
        amount = parse_decimal(require_value(values, "amount"))
        currency = require_value(values, "currency")
        rate_key = values.get("rate", DEFAULT_RATE_KEY)
        partner = find_partner(context.application.bot_data["db"], values["partner"]) if values.get("partner") else None
        if values.get("partner") and partner is None:
            raise ValueError(f"Partner not found: {values['partner']}")
        quote_obj = context.application.bot_data["rate_store"].load()[rate_key]
        txn = quote_transaction(
            customer_label=customer,
            amount=amount,
            currency=currency,
            quote=quote_obj,
            staff_id=str(update.effective_user.id),
            partner_id=int(partner["id"]) if partner else None,
            note=values.get("note", ""),
        )
        ref = create_transaction(context.application.bot_data["db"], txn, update.effective_user.id)
    except (KeyError, ValueError) as exc:
        await update.effective_message.reply_text(
            f"{exc}\nUsage: /newtxn customer=A amount=1000 currency=thb rate=market partner=Desk1 note=..."
        )
        return
    await update.effective_message.reply_text(f"Created {ref}: {format_txn(get_transaction(context.application.bot_data['db'], ref))}")


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not context.args:
        await update.effective_message.reply_text("Usage: /status TXN-YYYYMMDD-001")
        return
    try:
        txn = get_transaction(context.application.bot_data["db"], context.args[0])
    except ValueError as exc:
        await update.effective_message.reply_text(str(exc))
        return
    await update.effective_message.reply_text(format_txn(txn))


async def pending(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text("Staff only.")
        return
    txns = list_transactions(context.application.bot_data["db"], "pending", 20)
    await update.effective_message.reply_text(format_txn_list(txns, "No pending transactions."))


async def settle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text("Staff only.")
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /settle TXN-YYYYMMDD-001")
        return
    try:
        transition(context.application.bot_data["db"], context.args[0], "settled", update.effective_user.id)
    except ValueError as exc:
        await update.effective_message.reply_text(str(exc))
        return
    await update.effective_message.reply_text(f"Settled {context.args[0]}.")


async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text("Staff only.")
        return
    confirmed = account_balances(context.application.bot_data["db"])
    expected = pending_exposure(context.application.bot_data["db"])
    await update.effective_message.reply_text(
        "Confirmed balances:\n"
        f"{format_balances(confirmed)}\n\n"
        "Pending exposure:\n"
        f"{format_balances(expected)}"
    )


async def partner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text("Staff only.")
        return
    db = context.application.bot_data["db"]
    if not context.args:
        partners = list_partners(db)
        await update.effective_message.reply_text(format_partners(partners))
        return
    name = " ".join(context.args)
    existing = find_partner(db, name)
    if existing:
        await update.effective_message.reply_text(f"Partner exists: #{existing['id']} {existing['name']}")
        return
    partner_id = create_partner(db, name, actor_id=update.effective_user.id)
    await update.effective_message.reply_text(f"Created partner #{partner_id}: {name}")


async def account(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update, context):
        await update.effective_message.reply_text("Admin only.")
        return
    db = context.application.bot_data["db"]
    if not context.args:
        await update.effective_message.reply_text(format_accounts(list_accounts(db)))
        return
    values = parse_key_values(context.args)
    try:
        account_id = create_account(
            db,
            require_value(values, "name"),
            require_value(values, "type"),
            require_value(values, "currency"),
            actor_id=update.effective_user.id,
        )
    except ValueError as exc:
        await update.effective_message.reply_text(f"{exc}\nUsage: /account name=THB Cash type=cash currency=THB")
        return
    await update.effective_message.reply_text(f"Created account #{account_id}.")


async def adjust(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update, context):
        await update.effective_message.reply_text("Admin only.")
        return
    values = parse_key_values(context.args)
    try:
        manual_adjust(
            context.application.bot_data["db"],
            int(require_value(values, "account")),
            require_value(values, "currency"),
            parse_signed_decimal(require_value(values, "amount")),
            values.get("note", ""),
            update.effective_user.id,
        )
    except ValueError as exc:
        await update.effective_message.reply_text(f"{exc}\nUsage: /adjust account=1 amount=1000 currency=THB note=Opening")
        return
    await update.effective_message.reply_text("Adjustment recorded.")


async def audit_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update, context):
        await update.effective_message.reply_text("Admin only.")
        return
    limit = int(context.args[0]) if context.args else 10
    rows = audit.recent(context.application.bot_data["db"], limit)
    if not rows:
        await update.effective_message.reply_text("No audit entries.")
        return
    await update.effective_message.reply_text("\n".join(
        f"#{row['id']} {row['created_at']} {row['action']} {row['entity_type']}:{row['entity_id']} actor={row['actor_id']}"
        for row in rows
    ))


def parse_optional_decimal(value: str | None) -> Decimal | None:
    return None if value is None else parse_decimal(value)


def require_value(values: dict[str, str], key: str) -> str:
    value = values.get(key)
    if not value:
        raise ValueError(f"{key}= is required")
    return value


def is_admin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user = update.effective_user
    return user is not None and user.id in context.application.bot_data["admin_user_ids"]


def is_staff(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user = update.effective_user
    return user is not None and user.id in context.application.bot_data["staff_user_ids"]


def format_txn(txn: dict[str, object]) -> str:
    return (
        f"{txn['ref']} {txn['status']}\n"
        f"Customer: {txn['customer_label']}\n"
        f"Send: {txn['send_amount']} {txn['send_currency']}\n"
        f"Receive: {txn['receive_amount']} {txn['receive_currency']}\n"
        f"Rate: {txn['rate_key']} at {txn['rate_value']}\n"
        f"Created: {txn['created_at']}"
    )


def format_txn_list(txns: list[dict[str, object]], empty: str) -> str:
    if not txns:
        return empty
    return "\n\n".join(format_txn(txn) for txn in txns)


def format_balances(rows: list[dict[str, object]]) -> str:
    if not rows:
        return "None"
    return "\n".join(f"#{row['id']} {row['name']}: {format_decimal(row['amount'])} {row['currency']}" for row in rows)


def format_partners(rows: list[dict[str, object]]) -> str:
    if not rows:
        return "No partners."
    return "\n".join(f"#{row['id']} {row['name']}" for row in rows)


def format_accounts(rows: list[dict[str, object]]) -> str:
    if not rows:
        return "No accounts."
    return "\n".join(f"#{row['id']} {row['name']} ({row['type']}, {row['currency']})" for row in rows)


def build_application() -> Application:
    load_dotenv()
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required")

    db = Database(db_file())
    app = Application.builder().token(token).build()
    app.bot_data["db"] = db
    app.bot_data["rate_store"] = RateStore(db, rates_file())
    app.bot_data["admin_user_ids"] = admin_user_ids()
    app.bot_data["staff_user_ids"] = staff_user_ids()
    app.bot_data["rate_stale_hours"] = rate_stale_hours()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", start))
    app.add_handler(CommandHandler("rate", rate))
    app.add_handler(CommandHandler("official", official))
    app.add_handler(CommandHandler("bank", bank))
    app.add_handler(CommandHandler("market", market))
    app.add_handler(CommandHandler("calc", calc))
    app.add_handler(CommandHandler("quote", quote))
    app.add_handler(CommandHandler("setrate", setrate))
    app.add_handler(CommandHandler("newtxn", newtxn))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("pending", pending))
    app.add_handler(CommandHandler("settle", settle))
    app.add_handler(CommandHandler("balance", balance))
    app.add_handler(CommandHandler("partner", partner))
    app.add_handler(CommandHandler("account", account))
    app.add_handler(CommandHandler("adjust", adjust))
    app.add_handler(CommandHandler("audit", audit_command))
    return app


def main() -> None:
    app = build_application()
    LOGGER.info("Starting MMK/THB exchange bot")
    app.run_polling()


if __name__ == "__main__":
    main()
