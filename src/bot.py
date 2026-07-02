from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
import logging
import os
import sqlite3
from time import monotonic

from telegram import BotCommand, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, Update
from telegram.error import BadRequest
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes, ConversationHandler, MessageHandler, filters

from . import audit
from .balances import account_balances, partner_position_labels, pending_exposure
from .billing import billing_state as make_billing_state, format_billing_state, suspended_message
from .config import (
    alert_pending_hours,
    alert_push_interval_minutes,
    admin_user_ids,
    backup_dir,
    backup_push_interval_hours,
    backup_retention_days,
    billing_period_end,
    billing_plan,
    billing_status,
    daily_report_time,
    db_file,
    export_dir,
    load_dotenv,
    ops_chat_id,
    rate_stale_hours,
    rates_file,
    remote_backup_dir,
    staff_user_ids,
)
from .data_ops import backup_database, export_csv, format_restore_drill, mirror_backup_to_remote, remote_restore_drill, restore_drill
from .db import Database
from .formatting import DISCLAIMER, format_decimal, format_quote, format_rate_list
from .integrity import format_integrity_issues, validate_database
from .ledger import correct_transaction, create_transaction, daily_report, get_transaction, get_transaction_by_status_token, list_transactions, manual_adjust, quote_transaction, transition
from .media import screenshot_hash_from_message
from .onboarding import format_setup_status, seed_default_accounts, setup_status
from .operator_ux import (
    GUIDED_NEWTXN_FIELDS,
    format_guided_newtxn_prompt,
    format_guided_newtxn_summary,
    format_menu_text,
    format_newtxn_confirmation,
    format_newtxn_template,
    format_pending_summary,
    format_role_denied,
    format_setrate_template,
    format_whoami,
    is_skip_marker,
    make_txn_callback,
    parse_daily_time,
    parse_txn_callback,
    role_names,
)
from .parsing import parse_key_values
from .partners import create_account, create_partner, find_partner, list_accounts, list_partners
from .rates import DEFAULT_RATE_KEY, RATE_KEYS, RateStore, convert, parse_decimal, parse_signed_decimal, rate_for_direction
from .reconciliation import format_alerts, reconciliation_alerts
from .transaction_formatting import format_public_txn


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
LOGGER = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)


GUIDED_NEWTXN_COLLECT, GUIDED_NEWTXN_CONFIRM = range(2)
GUIDED_NEWTXN_SESSION_KEY = "guided_newtxn"
PUBLIC_TRACK_LIMIT = 20
PUBLIC_TRACK_WINDOW_SECONDS = 300.0


HELP = """MMK/THB exchange ledger

Public:
/rate - all rates
/market - admin-maintained market quote
/bank - bank/cash quote
/official - reference and CBM rates
/calc 1000 thb [market|bank|cbm|reference]
/quote 1000 thb [market|bank|cbm|reference]
/track TOKEN - customer-safe transaction status
/terms - records-only terms
/whoami - show your Telegram ID and current role
/menu - role-aware command menu

Staff:
/setup - onboarding checklist
/newtxn customer=A amount=1000 currency=thb rate=market partner=Desk1 cost_rate=127
/deal - alias for /newtxn
/pending - pending transactions
/status TXN-YYYYMMDD-001 - internal transaction status
/paid TXN-YYYYMMDD-001 - mark customer paid, settlement still pending
/settle TXN-YYYYMMDD-001 - mark settled
/done TXN-YYYYMMDD-001 - alias for /settle
/cancel TXN-YYYYMMDD-001 - cancel expected movements
/dispute TXN-YYYYMMDD-001 - mark disputed
/correct TXN-YYYYMMDD-001 customer=A amount=... currency=thb rate=market
/balance - balances and partner positions
/report - daily close report
/today - alias for /report
/alerts - reconciliation alerts
/risk - alias for /alerts
/billing - billing status and write access
/partner Desk1 - create/list partners

Admin:
/setrate market buy=125 sell=127 note=Desk quote
/account name=THB Cash type=cash currency=THB
/adjust account=1 amount=1000 currency=THB note=Opening balance
/backup - write SQLite backup
/restore_drill - backup and verify restore readability
/remote_restore_drill - verify latest mirrored backup
/export - write CSV export
/doctor - integrity check
/audit 10 - recent audit log

Records only. No custody or payment execution."""


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await menu(update, context)


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    roles = roles_for_update(update, context)
    state = context.application.bot_data["billing_state"]
    await update.effective_message.reply_text(
        format_menu_text(roles, state.status),
        reply_markup=role_keyboard(update, context),
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(HELP, reply_markup=role_keyboard(update, context))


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


async def deal(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    return await newtxn(update, context)


async def today(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await report(update, context)


async def risk(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await alerts(update, context)


async def done(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await settle(update, context)


async def paid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await transition_command(update, context, "paid")


async def terms(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Records only. No custody, no payment execution, no escrow, no trade matching, and no remittance instructions. "
        "Operators remain responsible for licensing, compliance, customer checks, settlement actions, and record accuracy."
    )


async def whoami(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if user is None:
        await update.effective_message.reply_text("No Telegram user is attached to this update.")
        return
    await update.effective_message.reply_text(
        format_whoami(
            user.id,
            user.username,
            context.application.bot_data["admin_user_ids"],
            context.application.bot_data["staff_user_ids"],
        )
    )


async def setrate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    admins: set[int] = context.application.bot_data["admin_user_ids"]
    if user is None or user.id not in admins:
        await update.effective_message.reply_text(role_denied_message(update, context, "admin"))
        return
    if not await ensure_writes_allowed(update, context):
        return

    if not context.args:
        await update.effective_message.reply_text(format_setrate_template(), reply_markup=role_keyboard(update, context))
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
    except (sqlite3.DatabaseError, ValueError) as exc:
        await update.effective_message.reply_text(str(exc))
        return

    await update.effective_message.reply_text(f"Updated:\n\n{format_quote(quote)}")


async def reply_one_quote(update: Update, context: ContextTypes.DEFAULT_TYPE, key: str) -> None:
    store: RateStore = context.application.bot_data["rate_store"]
    quote = store.load()[key]
    await update.effective_message.reply_text(
        f"{format_quote(quote, context.application.bot_data['rate_stale_hours'])}\n\n{DISCLAIMER}"
    )


async def newtxn(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return ConversationHandler.END
    if not await ensure_writes_allowed(update, context):
        return ConversationHandler.END
    if not context.args:
        return await start_guided_newtxn(update, context)
    values = parse_key_values(context.args)
    try:
        created = await create_newtxn_from_values(update, context, values)
    except (KeyError, sqlite3.DatabaseError, ValueError) as exc:
        await update.effective_message.reply_text(
            f"{exc}\nUsage: /newtxn customer=A amount=1000 currency=thb rate=market partner=Desk1 note=..."
        )
        return ConversationHandler.END
    await update.effective_message.reply_text(
        format_newtxn_confirmation(created),
        reply_markup=txn_keyboard_for_status(created),
    )
    return ConversationHandler.END


async def create_newtxn_from_values(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    values: dict[str, str],
) -> dict[str, object]:
    customer = require_value(values, "customer")
    amount = parse_decimal(require_value(values, "amount"))
    currency = require_value(values, "currency")
    rate_key = values.get("rate", DEFAULT_RATE_KEY) or DEFAULT_RATE_KEY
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
        cost_rate_value=parse_optional_decimal(values.get("cost_rate")),
        note=values.get("note", ""),
    )
    screenshot_hash = values.get("screenshot_hash") or await screenshot_hash_from_message(update.effective_message)
    txn = replace(txn, screenshot_hash=screenshot_hash)
    ref = create_transaction(context.application.bot_data["db"], txn, update.effective_user.id)
    return get_transaction(context.application.bot_data["db"], ref)


async def start_guided_newtxn(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data[GUIDED_NEWTXN_SESSION_KEY] = {"field_index": 0, "values": {}}
    await update.effective_message.reply_text(
        f"Guided new transaction\n\n{format_guided_newtxn_prompt(GUIDED_NEWTXN_FIELDS[0])}\n\nSend /stop to discard.",
        reply_markup=guided_newtxn_keyboard(GUIDED_NEWTXN_FIELDS[0]),
    )
    return GUIDED_NEWTXN_COLLECT


async def guided_newtxn_collect(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return ConversationHandler.END
    session = context.user_data.get(GUIDED_NEWTXN_SESSION_KEY)
    if not isinstance(session, dict):
        return await start_guided_newtxn(update, context)
    field_index = int(session["field_index"])
    field = GUIDED_NEWTXN_FIELDS[field_index]
    text = (update.effective_message.text or "").strip()
    if not text:
        await update.effective_message.reply_text(format_guided_newtxn_prompt(field))
        return GUIDED_NEWTXN_COLLECT
    if is_skip_marker(text) and field in {"customer", "amount", "currency"}:
        await update.effective_message.reply_text(f"{field}= is required.\n\n{format_guided_newtxn_prompt(field)}")
        return GUIDED_NEWTXN_COLLECT
    values = session["values"]
    if not is_skip_marker(text):
        values[field] = text
    elif field in {"rate"}:
        values[field] = DEFAULT_RATE_KEY

    field_index += 1
    if field_index >= len(GUIDED_NEWTXN_FIELDS):
        await update.effective_message.reply_text(format_guided_newtxn_summary(values), reply_markup=guided_newtxn_keyboard("confirm"))
        return GUIDED_NEWTXN_CONFIRM

    session["field_index"] = field_index
    next_field = GUIDED_NEWTXN_FIELDS[field_index]
    await update.effective_message.reply_text(format_guided_newtxn_prompt(next_field), reply_markup=guided_newtxn_keyboard(next_field))
    return GUIDED_NEWTXN_COLLECT


async def guided_newtxn_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return ConversationHandler.END
    answer = (update.effective_message.text or "").strip().lower()
    if answer not in {"yes", "y", "no", "n"}:
        await update.effective_message.reply_text("Reply yes to create, or no to discard.")
        return GUIDED_NEWTXN_CONFIRM
    session = context.user_data.get(GUIDED_NEWTXN_SESSION_KEY)
    context.user_data.pop(GUIDED_NEWTXN_SESSION_KEY, None)
    if answer in {"no", "n"}:
        await update.effective_message.reply_text("Discarded.")
        return ConversationHandler.END
    if not await ensure_writes_allowed(update, context):
        return ConversationHandler.END
    if not isinstance(session, dict):
        await update.effective_message.reply_text("Session expired. Send /newtxn to start again.")
        return ConversationHandler.END
    try:
        created = await create_newtxn_from_values(update, context, session["values"])
    except (KeyError, sqlite3.DatabaseError, ValueError) as exc:
        await update.effective_message.reply_text(f"{exc}\nDiscarded. Send /newtxn to start again.")
        return ConversationHandler.END
    await update.effective_message.reply_text(
        format_newtxn_confirmation(created),
        reply_markup=txn_keyboard_for_status(created),
    )
    return ConversationHandler.END


async def guided_newtxn_abort(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.pop(GUIDED_NEWTXN_SESSION_KEY, None)
    await update.effective_message.reply_text("Discarded.")
    return ConversationHandler.END


async def track(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not public_track_allowed(update, context):
        await update.effective_message.reply_text("Too many status checks. Try again in a few minutes.")
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /track TOKEN")
        return
    try:
        txn = get_transaction_by_status_token(context.application.bot_data["db"], context.args[0])
    except ValueError as exc:
        await update.effective_message.reply_text(str(exc))
        return
    await update.effective_message.reply_text(format_public_txn(txn))


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /status TXN-YYYYMMDD-001")
        return
    try:
        txn = get_transaction(context.application.bot_data["db"], context.args[0])
    except ValueError as exc:
        await update.effective_message.reply_text(str(exc))
        return
    await update.effective_message.reply_text(format_txn(txn), reply_markup=txn_keyboard_for_status(txn))


async def pending(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return
    pending_txns = list_transactions(context.application.bot_data["db"], "pending", 20)
    paid_txns = list_transactions(context.application.bot_data["db"], "paid", 20)
    txns = sorted([*pending_txns, *paid_txns], key=lambda txn: int(txn["id"]), reverse=True)[:20]
    if not txns:
        await update.effective_message.reply_text("No open transactions.")
        return
    shown = txns[:10]
    await update.effective_message.reply_text(format_pending_summary(txns))
    for txn in shown:
        await update.effective_message.reply_text(format_txn(txn), reply_markup=txn_keyboard_for_status(txn))


async def setup(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return
    db = context.application.bot_data["db"]
    rate_store = context.application.bot_data["rate_store"]
    if context.args and context.args[0].lower() == "seed":
        if not is_admin(update, context):
            await update.effective_message.reply_text(role_denied_message(update, context, "admin"))
            return
        if not await ensure_writes_allowed(update, context):
            return
        try:
            created = seed_default_accounts(db, update.effective_user.id)
        except sqlite3.DatabaseError as exc:
            await update.effective_message.reply_text(str(exc))
            return
        await update.effective_message.reply_text(f"Seeded {len(created)} default accounts.\n\n{format_setup_status(setup_status(db, rate_store))}")
        return
    await update.effective_message.reply_text(format_setup_status(setup_status(db, rate_store)))


async def settle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return
    if not await ensure_writes_allowed(update, context):
        return
    if not context.args:
        await update.effective_message.reply_text("Usage: /settle TXN-YYYYMMDD-001")
        return
    try:
        transition(context.application.bot_data["db"], context.args[0], "settled", update.effective_user.id)
    except (sqlite3.DatabaseError, ValueError) as exc:
        await update.effective_message.reply_text(str(exc))
        return
    await update.effective_message.reply_text(f"Settled {context.args[0]}.")


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await transition_command(update, context, "cancelled")


async def void(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await transition_command(update, context, "cancelled")


async def dispute(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await transition_command(update, context, "disputed")


async def correct(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return
    if not await ensure_writes_allowed(update, context):
        return
    if len(context.args) < 2:
        await update.effective_message.reply_text(
            "Usage: /correct TXN-YYYYMMDD-001 customer=A amount=1000 currency=thb rate=market partner=Desk1"
        )
        return
    original_ref = context.args[0]
    values = parse_key_values(context.args[1:])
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
            cost_rate_value=parse_optional_decimal(values.get("cost_rate")),
            note=values.get("note", ""),
        )
        screenshot_hash = values.get("screenshot_hash") or await screenshot_hash_from_message(update.effective_message)
        txn = replace(txn, screenshot_hash=screenshot_hash)
        new_ref = correct_transaction(context.application.bot_data["db"], original_ref, txn, update.effective_user.id)
    except (KeyError, sqlite3.DatabaseError, ValueError) as exc:
        await update.effective_message.reply_text(str(exc))
        return
    await update.effective_message.reply_text(f"Corrected {original_ref}; replacement is {new_ref}.")


async def transition_command(update: Update, context: ContextTypes.DEFAULT_TYPE, status: str) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return
    if not await ensure_writes_allowed(update, context):
        return
    if not context.args:
        command = "cancel" if status == "cancelled" else status
        await update.effective_message.reply_text(f"Usage: /{command} TXN-YYYYMMDD-001")
        return
    try:
        transition(context.application.bot_data["db"], context.args[0], status, update.effective_user.id)
    except (sqlite3.DatabaseError, ValueError) as exc:
        await update.effective_message.reply_text(str(exc))
        return
    if status == "paid":
        await update.effective_message.reply_text(f"Marked customer paid; still open until /settle {context.args[0]}.")
        return
    await update.effective_message.reply_text(f"Marked {context.args[0]} {status}.")


async def txn_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None:
        return
    user = query.from_user
    if user is None or user.id not in context.application.bot_data["staff_user_ids"]:
        await query.answer("Staff only.", show_alert=True)
        return

    try:
        action, ref = parse_txn_callback(query.data or "")
    except ValueError:
        await query.answer("Invalid transaction action.", show_alert=True)
        return

    write_actions = {"paid", "settle", "cancel", "dispute"}
    if action in write_actions:
        state = context.application.bot_data["billing_state"]
        if not state.allows_writes:
            await query.answer(suspended_message(state), show_alert=True)
            return

    db = context.application.bot_data["db"]
    try:
        if action == "status":
            txn = get_transaction(db, ref)
            await edit_callback_message(query, format_txn(txn), reply_markup=txn_keyboard_for_status(txn))
            await query.answer()
            return
        if action == "confirm_settle":
            txn = get_transaction(db, ref)
            await edit_callback_message(
                query,
                f"{format_txn(txn)}\n\nConfirm done? This will post expected movements to confirmed balances.",
                reply_markup=txn_action_keyboard(ref, confirm="settle"),
            )
            await query.answer()
            return
        if action == "confirm_paid":
            txn = get_transaction(db, ref)
            await edit_callback_message(
                query,
                f"{format_txn(txn)}\n\nConfirm customer paid? This keeps the transaction open until final settlement.",
                reply_markup=txn_action_keyboard(ref, confirm="paid"),
            )
            await query.answer()
            return
        if action == "confirm_cancel":
            txn = get_transaction(db, ref)
            await edit_callback_message(
                query,
                f"{format_txn(txn)}\n\nConfirm cancel? Expected movements will be removed from exposure.",
                reply_markup=txn_action_keyboard(ref, confirm="cancel"),
            )
            await query.answer()
            return
        if action == "confirm_dispute":
            txn = get_transaction(db, ref)
            await edit_callback_message(
                query,
                f"{format_txn(txn)}\n\nConfirm dispute? Expected movements will be removed from exposure.",
                reply_markup=txn_action_keyboard(ref, confirm="dispute"),
            )
            await query.answer()
            return

        target_status = {"paid": "paid", "settle": "settled", "cancel": "cancelled", "dispute": "disputed"}[action]
        transition(db, ref, target_status, user.id)
        txn = get_transaction(db, ref)
    except (KeyError, sqlite3.DatabaseError, ValueError) as exc:
        await query.answer(str(exc), show_alert=True)
        return

    await edit_callback_message(query, format_txn(txn), reply_markup=txn_keyboard_for_status(txn))
    await query.answer(f"Marked {target_status}.")


async def balance(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return
    confirmed = account_balances(context.application.bot_data["db"])
    expected = pending_exposure(context.application.bot_data["db"])
    await update.effective_message.reply_text(
        "Confirmed balances:\n"
        f"{format_balances(confirmed)}\n\n"
        "Pending exposure:\n"
        f"{format_balances(expected)}\n\n"
        "Partner positions:\n"
        f"{format_partner_positions(context.application.bot_data['db'])}"
    )


async def report(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return
    day = context.args[0] if context.args else None
    report_data = daily_report(context.application.bot_data["db"], day)
    confirmed = account_balances(context.application.bot_data["db"])
    expected = pending_exposure(context.application.bot_data["db"])
    await update.effective_message.reply_text(format_report(report_data, confirmed, expected, context.application.bot_data["db"]))


async def alerts(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return
    pending_hours = context.application.bot_data["alert_pending_hours"]
    await update.effective_message.reply_text(
        format_alerts(reconciliation_alerts(context.application.bot_data["db"], pending_hours))
    )


async def billing(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return
    await update.effective_message.reply_text(format_billing_state(context.application.bot_data["billing_state"]))


async def partner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_staff(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "staff"))
        return
    db = context.application.bot_data["db"]
    if not context.args:
        partners = list_partners(db)
        await update.effective_message.reply_text(format_partners(partners))
        return
    if not await ensure_writes_allowed(update, context):
        return
    name = " ".join(context.args)
    existing = find_partner(db, name)
    if existing:
        await update.effective_message.reply_text(f"Partner exists: #{existing['id']} {existing['name']}")
        return
    try:
        partner_id = create_partner(db, name, actor_id=update.effective_user.id)
    except (sqlite3.DatabaseError, ValueError) as exc:
        await update.effective_message.reply_text(str(exc))
        return
    await update.effective_message.reply_text(f"Created partner #{partner_id}: {name}")


async def account(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "admin"))
        return
    db = context.application.bot_data["db"]
    if not context.args:
        await update.effective_message.reply_text(format_accounts(list_accounts(db)))
        return
    if not await ensure_writes_allowed(update, context):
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
    except (sqlite3.DatabaseError, ValueError) as exc:
        await update.effective_message.reply_text(f"{exc}\nUsage: /account name=THB Cash type=cash currency=THB")
        return
    await update.effective_message.reply_text(f"Created account #{account_id}.")


async def adjust(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "admin"))
        return
    if not await ensure_writes_allowed(update, context):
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
    except (sqlite3.DatabaseError, ValueError) as exc:
        await update.effective_message.reply_text(f"{exc}\nUsage: /adjust account=1 amount=1000 currency=THB note=Opening")
        return
    await update.effective_message.reply_text("Adjustment recorded.")


async def audit_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "admin"))
        return
    try:
        limit = int(context.args[0]) if context.args else 10
    except ValueError:
        await update.effective_message.reply_text("Usage: /audit 10")
        return
    if limit <= 0:
        await update.effective_message.reply_text("Limit must be greater than zero.")
        return
    rows = audit.recent(context.application.bot_data["db"], limit)
    if not rows:
        await update.effective_message.reply_text("No audit entries.")
        return
    await update.effective_message.reply_text("\n".join(
        f"#{row['id']} {row['created_at']} {row['action']} {row['entity_type']}:{row['entity_id']} actor={row['actor_id']}"
        for row in rows
    ))


async def backup(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "admin"))
        return
    try:
        path = backup_database(
            context.application.bot_data["db"],
            context.application.bot_data["backup_dir"],
            context.application.bot_data["backup_retention_days"],
        )
        remote_dir = context.application.bot_data.get("remote_backup_dir")
        mirrored = mirror_backup_to_remote(path, remote_dir) if remote_dir else []
    except (OSError, sqlite3.DatabaseError) as exc:
        await update.effective_message.reply_text(str(exc))
        return
    text = f"Backup written: {path}"
    if mirrored:
        text += f"\nRemote mirror: {mirrored[0].parent}"
    await update.effective_message.reply_text(text)


async def export(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "admin"))
        return
    try:
        paths = export_csv(context.application.bot_data["db"], context.application.bot_data["export_dir"])
    except (OSError, sqlite3.DatabaseError) as exc:
        await update.effective_message.reply_text(str(exc))
        return
    await update.effective_message.reply_text(f"Exported {len(paths)} CSV files to {paths[0].parent}")


async def restore_drill_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "admin"))
        return
    try:
        result = restore_drill(
            context.application.bot_data["db"],
            context.application.bot_data["backup_dir"],
            context.application.bot_data["backup_retention_days"],
        )
    except (OSError, sqlite3.DatabaseError) as exc:
        await update.effective_message.reply_text(str(exc))
        return
    await update.effective_message.reply_text(format_restore_drill(result))


async def remote_restore_drill_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "admin"))
        return
    remote_dir = context.application.bot_data.get("remote_backup_dir")
    if remote_dir is None:
        await update.effective_message.reply_text("REMOTE_BACKUP_DIR is not configured.")
        return
    try:
        result = remote_restore_drill(remote_dir)
    except (OSError, sqlite3.DatabaseError) as exc:
        await update.effective_message.reply_text(str(exc))
        return
    await update.effective_message.reply_text(format_restore_drill(result))


async def doctor(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update, context):
        await update.effective_message.reply_text(role_denied_message(update, context, "admin"))
        return
    await update.effective_message.reply_text(format_integrity_issues(validate_database(context.application.bot_data["db"])))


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


def roles_for_update(update: Update, context: ContextTypes.DEFAULT_TYPE) -> list[str]:
    user = update.effective_user
    if user is None:
        return ["public"]
    return role_names(
        user.id,
        context.application.bot_data["admin_user_ids"],
        context.application.bot_data["staff_user_ids"],
    )


def role_keyboard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> ReplyKeyboardMarkup:
    roles = roles_for_update(update, context)
    rows = [
        ["/rate", "/calc 1000 thb"],
        ["/track TOKEN", "/whoami"],
        ["/menu", "/terms"],
    ]
    if "staff" in roles:
        rows = [
            ["/newtxn", "/pending"],
            ["/report", "/alerts"],
            ["/balance", "/track TOKEN"],
            ["/rate", "/billing"],
            ["/menu"],
        ]
    if "admin" in roles:
        rows.extend(
            [
                ["/setrate", "/backup"],
                ["/doctor", "/export"],
            ]
        )
    return ReplyKeyboardMarkup(rows, resize_keyboard=True, is_persistent=True)


def guided_newtxn_keyboard(field: str) -> ReplyKeyboardMarkup:
    rows_by_field = {
        "customer": [["/stop"]],
        "amount": [["/stop"]],
        "currency": [["THB", "MMK"], ["/stop"]],
        "rate": [["market", "bank"], ["cbm", "reference"], ["Skip", "/stop"]],
        "partner": [["Skip"], ["/stop"]],
        "cost_rate": [["Skip"], ["/stop"]],
        "note": [["Skip"], ["/stop"]],
        "confirm": [["yes", "no"], ["/stop"]],
    }
    return ReplyKeyboardMarkup(rows_by_field.get(field, [["/stop"]]), resize_keyboard=True, one_time_keyboard=True)


CLOSED_TRANSACTION_STATUSES = {"settled", "cancelled", "disputed"}


def txn_action_keyboard(ref: str, confirm: str | None = None) -> InlineKeyboardMarkup:
    if confirm == "settle":
        return InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("Confirm done", callback_data=make_txn_callback("settle", ref))],
                [InlineKeyboardButton("Back", callback_data=make_txn_callback("status", ref))],
            ]
        )
    if confirm == "paid":
        return InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("Confirm customer paid", callback_data=make_txn_callback("paid", ref))],
                [InlineKeyboardButton("Back", callback_data=make_txn_callback("status", ref))],
            ]
        )
    if confirm == "cancel":
        return InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("Confirm cancel", callback_data=make_txn_callback("cancel", ref))],
                [InlineKeyboardButton("Back", callback_data=make_txn_callback("status", ref))],
            ]
        )
    if confirm == "dispute":
        return InlineKeyboardMarkup(
            [
                [InlineKeyboardButton("Confirm dispute", callback_data=make_txn_callback("dispute", ref))],
                [InlineKeyboardButton("Back", callback_data=make_txn_callback("status", ref))],
            ]
        )
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("Done", callback_data=make_txn_callback("confirm_settle", ref)),
                InlineKeyboardButton("Customer paid", callback_data=make_txn_callback("confirm_paid", ref)),
            ],
            [
                InlineKeyboardButton("Status", callback_data=make_txn_callback("status", ref)),
            ],
            [
                InlineKeyboardButton("Cancel", callback_data=make_txn_callback("confirm_cancel", ref)),
                InlineKeyboardButton("Dispute", callback_data=make_txn_callback("confirm_dispute", ref)),
            ],
        ]
    )


def txn_keyboard_for_status(txn: dict[str, object]) -> InlineKeyboardMarkup | None:
    if str(txn["status"]) in CLOSED_TRANSACTION_STATUSES:
        return None
    return txn_action_keyboard(str(txn["ref"]))


def public_track_allowed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user = update.effective_user
    key = str(user.id) if user is not None else "anonymous"
    now = monotonic()
    hits_by_key = context.application.bot_data.setdefault("public_track_hits", {})
    hits = [hit for hit in hits_by_key.get(key, []) if now - hit < PUBLIC_TRACK_WINDOW_SECONDS]
    if len(hits) >= PUBLIC_TRACK_LIMIT:
        hits_by_key[key] = hits
        return False
    hits.append(now)
    hits_by_key[key] = hits
    return True


async def edit_callback_message(query: object, text: str, reply_markup: InlineKeyboardMarkup | None = None) -> None:
    try:
        await query.edit_message_text(text, reply_markup=reply_markup)
    except BadRequest as exc:
        if "Message is not modified" in str(exc):
            return
        raise


async def ensure_writes_allowed(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    state = context.application.bot_data["billing_state"]
    if state.allows_writes:
        return True
    await update.effective_message.reply_text(suspended_message(state))
    return False


def role_denied_message(update: Update, context: ContextTypes.DEFAULT_TYPE, required: str) -> str:
    user = update.effective_user
    return format_role_denied(required, user.id if user is not None else None, user.username if user is not None else None)


def format_txn(txn: dict[str, object]) -> str:
    text = (
        f"{txn['ref']} {txn['status']}\n"
        f"Customer: {txn['customer_label']}\n"
        f"Send: {txn['send_amount']} {txn['send_currency']}\n"
        f"Receive: {txn['receive_amount']} {txn['receive_currency']}\n"
        f"Rate: {txn['rate_key']} at {txn['rate_value']}\n"
        f"Created: {txn['created_at']}"
    )
    if txn.get("status_token"):
        text += f"\nPublic token: {txn['status_token']}"
    if txn.get("profit_amount_mmk") is not None:
        text += f"\nP&L: {format_decimal(Decimal(str(txn['profit_amount_mmk'])))} MMK"
    return text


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


def format_partner_positions(db: Database) -> str:
    labels = partner_position_labels(db)
    return "\n".join(labels) if labels else "None"


def format_report(
    report_data: dict[str, object],
    balances: list[dict[str, object]],
    pending_rows: list[dict[str, object]],
    db: Database,
) -> str:
    status_counts = report_data["status_counts"]
    volume_by_currency = report_data["volume_by_currency"]
    status_text = ", ".join(f"{key}={value}" for key, value in sorted(status_counts.items())) or "none"
    volume_text = ", ".join(
        f"{format_decimal(amount)} {currency}" for currency, amount in sorted(volume_by_currency.items())
    ) or "none"
    profit = report_data["total_profit_mmk"]
    counted = report_data["counted_profit"]
    deal_count = int(report_data["deal_count"])
    uncosted = max(0, deal_count - int(counted))
    return (
        f"Daily report {report_data['date']}\n"
        f"Deals: {deal_count} ({status_text})\n"
        f"Volume sent: {volume_text}\n"
        f"P&L: {format_decimal(profit)} MMK from {counted} costed deals"
        f"{f'; {uncosted} uncosted' if uncosted else ''}\n\n"
        "Balances:\n"
        f"{format_balances(balances)}\n\n"
        "Open exposure:\n"
        f"{format_balances(pending_rows)}\n\n"
        "Partner positions:\n"
        f"{format_partner_positions(db)}"
    )


async def push_daily_report(context: ContextTypes.DEFAULT_TYPE) -> None:
    db: Database = context.application.bot_data["db"]
    chat_id = scheduled_chat_id(context)
    if chat_id is None:
        return
    await context.bot.send_message(
        chat_id=chat_id,
        text=format_report(daily_report(db), account_balances(db), pending_exposure(db), db),
    )


async def push_alerts(context: ContextTypes.DEFAULT_TYPE) -> None:
    db: Database = context.application.bot_data["db"]
    chat_id = scheduled_chat_id(context)
    if chat_id is None:
        return
    pending_hours = context.application.bot_data["alert_pending_hours"]
    alerts_found = reconciliation_alerts(db, pending_hours)
    if not alerts_found:
        return
    await context.bot.send_message(chat_id=chat_id, text=format_alerts(alerts_found))


async def push_backup(context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = scheduled_chat_id(context)
    if chat_id is None:
        return
    try:
        path = backup_database(
            context.application.bot_data["db"],
            context.application.bot_data["backup_dir"],
            context.application.bot_data["backup_retention_days"],
        )
        remote_dir = context.application.bot_data.get("remote_backup_dir")
        if remote_dir:
            mirror_backup_to_remote(path, remote_dir)
    except (OSError, sqlite3.DatabaseError) as exc:
        await context.bot.send_message(chat_id=chat_id, text=f"Scheduled backup failed: {exc}")
        return
    await context.bot.send_message(chat_id=chat_id, text=f"Scheduled backup written: {path}")


def scheduled_chat_id(context: ContextTypes.DEFAULT_TYPE) -> int | None:
    job = getattr(context, "job", None)
    if job is not None and isinstance(job.data, dict):
        value = job.data.get("chat_id")
        return int(value) if value is not None else None
    value = context.application.bot_data.get("ops_chat_id")
    return int(value) if value is not None else None


def register_scheduled_jobs(app: Application) -> None:
    chat_id = app.bot_data.get("ops_chat_id")
    report_time = app.bot_data.get("daily_report_time")
    alert_interval = int(app.bot_data.get("alert_push_interval_minutes") or 0)
    backup_interval = int(app.bot_data.get("backup_push_interval_hours") or 0)
    if chat_id is None or not (report_time or alert_interval or backup_interval):
        return

    job_queue = getattr(app, "job_queue", None)
    if job_queue is None:
        LOGGER.warning("Scheduled ops disabled because python-telegram-bot job-queue extras are not installed")
        return

    data = {"chat_id": chat_id}
    parsed_time = parse_daily_time(str(report_time))
    if parsed_time is not None:
        job_queue.run_daily(push_daily_report, time=parsed_time, data=data, name="daily-report")
    if alert_interval > 0:
        interval_seconds = alert_interval * 60
        job_queue.run_repeating(push_alerts, interval=interval_seconds, first=interval_seconds, data=data, name="alerts")
    if backup_interval > 0:
        interval_seconds = backup_interval * 3600
        job_queue.run_repeating(push_backup, interval=interval_seconds, first=interval_seconds, data=data, name="backup")


async def notify_startup(app: Application) -> None:
    await configure_bot_commands(app)
    chat_id = app.bot_data.get("ops_chat_id")
    if chat_id is None:
        return
    db: Database = app.bot_data["db"]
    row = db.conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
    schema_version = row["value"] if row else "unknown"
    state = app.bot_data["billing_state"]
    await send_ops_message(
        app,
        f"BorderLedger bot started\nSchema: {schema_version}\nBilling: {state.status}\nWrites allowed: {state.allows_writes}",
    )


async def configure_bot_commands(app: Application) -> None:
    commands = [
        BotCommand("menu", "Role-aware command menu"),
        BotCommand("rate", "Show rates"),
        BotCommand("calc", "Quote a conversion"),
        BotCommand("track", "Customer-safe status"),
        BotCommand("newtxn", "Record a transaction"),
        BotCommand("pending", "Open transactions"),
        BotCommand("report", "Daily close report"),
        BotCommand("alerts", "Risk alerts"),
        BotCommand("balance", "Balances"),
        BotCommand("billing", "Billing status"),
        BotCommand("backup", "Write backup"),
        BotCommand("remote_restore_drill", "Verify mirrored backup"),
        BotCommand("doctor", "Integrity check"),
    ]
    try:
        await app.bot.set_my_commands(commands)
    except Exception:
        LOGGER.exception("Failed to configure Telegram command menu")


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    LOGGER.exception("Unhandled Telegram bot error", exc_info=context.error)
    app = context.application
    error = context.error
    error_name = type(error).__name__ if error else "UnknownError"
    error_text = sanitize_ops_text(str(error) if error else "")
    await send_ops_message(app, f"Bot error: {error_name}\n{error_text[:1000]}")


async def send_ops_message(app: Application, text: str) -> None:
    chat_id = app.bot_data.get("ops_chat_id")
    if chat_id is None:
        return
    try:
        await app.bot.send_message(chat_id=int(chat_id), text=sanitize_ops_text(text))
    except Exception:
        LOGGER.exception("Failed to send ops notification")


def sanitize_ops_text(text: str) -> str:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    if token:
        text = text.replace(token, "<redacted-token>")
    return text


def build_application() -> Application:
    load_dotenv()
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is required")

    db = Database(db_file())
    app = Application.builder().token(token).post_init(notify_startup).build()
    app.bot_data["db"] = db
    app.bot_data["rate_store"] = RateStore(db, rates_file())
    app.bot_data["admin_user_ids"] = admin_user_ids()
    app.bot_data["staff_user_ids"] = staff_user_ids()
    app.bot_data["rate_stale_hours"] = rate_stale_hours()
    app.bot_data["alert_pending_hours"] = alert_pending_hours()
    app.bot_data["backup_dir"] = backup_dir()
    app.bot_data["remote_backup_dir"] = remote_backup_dir()
    app.bot_data["backup_retention_days"] = backup_retention_days()
    app.bot_data["export_dir"] = export_dir()
    app.bot_data["ops_chat_id"] = ops_chat_id()
    app.bot_data["daily_report_time"] = daily_report_time()
    app.bot_data["alert_push_interval_minutes"] = alert_push_interval_minutes()
    app.bot_data["backup_push_interval_hours"] = backup_push_interval_hours()
    app.bot_data["billing_state"] = make_billing_state(billing_status(), billing_plan(), billing_period_end())
    app.add_handler(CallbackQueryHandler(txn_action, pattern=r"^txn:"))
    app.add_handler(
        ConversationHandler(
            entry_points=[CommandHandler("newtxn", newtxn), CommandHandler("deal", deal)],
            states={
                GUIDED_NEWTXN_COLLECT: [MessageHandler(filters.TEXT & ~filters.COMMAND, guided_newtxn_collect)],
                GUIDED_NEWTXN_CONFIRM: [MessageHandler(filters.TEXT & ~filters.COMMAND, guided_newtxn_confirm)],
            },
            fallbacks=[CommandHandler("stop", guided_newtxn_abort)],
        )
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("menu", menu))
    app.add_handler(CommandHandler("rate", rate))
    app.add_handler(CommandHandler("official", official))
    app.add_handler(CommandHandler("bank", bank))
    app.add_handler(CommandHandler("market", market))
    app.add_handler(CommandHandler("calc", calc))
    app.add_handler(CommandHandler("quote", quote))
    app.add_handler(CommandHandler("track", track))
    app.add_handler(CommandHandler("terms", terms))
    app.add_handler(CommandHandler("whoami", whoami))
    app.add_handler(CommandHandler("setrate", setrate))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("pending", pending))
    app.add_handler(CommandHandler("setup", setup))
    app.add_handler(CommandHandler("paid", paid))
    app.add_handler(CommandHandler("settle", settle))
    app.add_handler(CommandHandler("done", done))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("void", void))
    app.add_handler(CommandHandler("dispute", dispute))
    app.add_handler(CommandHandler("correct", correct))
    app.add_handler(CommandHandler("balance", balance))
    app.add_handler(CommandHandler("report", report))
    app.add_handler(CommandHandler("today", today))
    app.add_handler(CommandHandler("alerts", alerts))
    app.add_handler(CommandHandler("risk", risk))
    app.add_handler(CommandHandler("billing", billing))
    app.add_handler(CommandHandler("partner", partner))
    app.add_handler(CommandHandler("account", account))
    app.add_handler(CommandHandler("adjust", adjust))
    app.add_handler(CommandHandler("backup", backup))
    app.add_handler(CommandHandler("restore_drill", restore_drill_command))
    app.add_handler(CommandHandler("remote_restore_drill", remote_restore_drill_command))
    app.add_handler(CommandHandler("export", export))
    app.add_handler(CommandHandler("doctor", doctor))
    app.add_handler(CommandHandler("audit", audit_command))
    app.add_error_handler(error_handler)
    register_scheduled_jobs(app)
    return app


def main() -> None:
    app = build_application()
    LOGGER.info("Starting MMK/THB exchange bot")
    app.run_polling()


if __name__ == "__main__":
    main()
