# Pilot Runbook

Status date: 2026-06-11

Use this for the first design-partner pilot. Goal: one operator runs real daily flows for two weeks without manual data fixes by the founder.

## Before Day 1

1. Create `.env` with `TELEGRAM_BOT_TOKEN`, `ADMIN_USER_IDS`, and `STAFF_USER_IDS`.
   If a user ID is unknown, have that user run `/whoami`.
2. Start the bot with `python3 -m src.bot`.
3. Admin runs `/setup seed`.
4. Staff runs `/setup` and confirms accounts/rates/partner checklist.
5. Admin runs `/setrate market buy=... sell=... note=Opening quote`.
6. Staff adds first partner with `/partner PartnerName`.
7. Admin runs `/doctor` and confirms integrity passes.
8. Optional: set `OPS_CHAT_ID` and scheduled push settings for daily report, alert, and backup notifications.
9. Admin runs `/backup`, `/restore_drill`, and `/export`.
10. Operator acknowledges `/terms`.

## Daily Ritual

Morning:

- Admin updates live market rate with `/setrate market buy=... sell=... note=...`.
- Staff checks `/setup` if onboarding is still incomplete.

Per deal:

- Staff records each deal with `/newtxn customer=... amount=... currency=thb rate=market partner=... cost_rate=... screenshot_hash=...`.
- Staff shares only the generated `/track TOKEN` with customers.
- Staff uses `/status REF` internally when a customer asks.

Settlement sweep:

- Staff checks `/pending`.
- Staff uses `/settle REF` for completed deals.
- Staff uses `/cancel REF` for mistakes or voided deals.
- Staff uses `/correct REF customer=... amount=... currency=... rate=...` when the intended replacement is known.
- Staff uses `/dispute REF` for unresolved or contested deals.

End of day:

- Staff runs `/report`.
- Staff runs `/alerts`.
- Admin runs `/backup`.
- Admin runs `/doctor`.

Weekly:

- Admin runs `/restore_drill`.
- Admin runs `/export`.
- Founder reviews alerts, disputed records, and any operator confusion.

Screenshot handling:

- Prefer attaching the customer screenshot to `/newtxn` or `/correct`; the bot hashes the image for duplicate detection.
- If the screenshot comes through another channel, staff can enter `screenshot_hash=...` manually.

## Pilot Success Gate

Continue only if:

- The operator records at least 10 real deals per active day.
- `/report` becomes part of the daily close.
- `/alerts` catches at least one real issue or near-miss across the pilot.
- Backup and restore drill pass.
- The operator says what they would pay and how they could pay.

## What Not To Do

- Do not execute payments from the software.
- Do not collect customer payment details.
- Do not match buyers and sellers.
- Do not promise a listed rate is executable.
- Do not share internal sequential transaction refs with customers; use `/track TOKEN`.
- Do not treat the terms stub as final legal advice.
