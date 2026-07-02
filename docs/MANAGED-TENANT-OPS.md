# Managed Tenant Operations Runbook

Status date: 2026-06-24

This runbook defines the minimum managed-SaaS operating model for one bot instance per operator.

## Tenant Registry

Maintain a private tenant registry outside customer ledger databases.

Required fields:

- tenant_id
- operator display name
- Telegram bot username
- hosting region
- deployment host
- database path or volume name
- backup target
- billing status
- plan
- admin Telegram IDs
- staff Telegram IDs
- created_at
- last_migration_version
- last_backup_at
- support contact

Do not store customer transaction content in the tenant registry.

## Provisioning Checklist

Skeleton command:

```bash
python scripts/provision_tenant.py \
  --tenant-id desk-a \
  --operator-name "Desk A" \
  --bot-token "$TELEGRAM_BOT_TOKEN" \
  --admin-ids 111111 \
  --staff-ids 111111,222222 \
  --ops-chat-id 333333 \
  --region singapore
```

This creates `tenants/<tenant-id>/.env`, tenant data directories, and `tenants/registry.json`.

1. Create tenant record.
2. Create BotFather token for the tenant bot.
3. Create isolated deployment directory or container volume.
4. Write tenant `.env` from template.
5. Configure `ADMIN_USER_IDS`, `STAFF_USER_IDS`, `OPS_CHAT_ID`, backup paths, and billing status.
6. Start container.
7. Run healthcheck.
8. Run `/setup seed`.
9. Set initial rates with `/setrate`.
10. Create initial partners.
11. Run test transaction from `/newtxn` to `/report`.
12. Run `/backup` and `/restore_drill`.
13. Record deployment and backup status in tenant registry.

## Migration Rollout

For every release:

1. Backup each tenant before migration.
2. Stop or pause bot polling.
3. Run healthcheck/migration on the tenant database.
4. Verify schema version.
5. Run `/doctor` or `python -m src.healthcheck`.
6. Start bot.
7. Record migration result in tenant registry.

Failed migration:

- Stop instance.
- Preserve failed DB and logs.
- Restore last verified backup.
- Do not retry automatically without inspecting the failure.

## Secrets

Pilot mode uses `.env` files.

Paid mode should use a real secret manager or host-level encrypted secret store. Rotate bot tokens and remove staff IDs during offboarding.

## Backup Freshness

Minimum paid requirement:

- Daily local backup.
- Daily off-host encrypted backup through `REMOTE_BACKUP_DIR` mounted to an encrypted remote storage path.
- Alert if no successful backup in 26 hours.
- Monthly restore test from off-host storage.

## Health Monitoring

Track per tenant:

- process running
- healthcheck result
- schema version
- last backup time
- last restore drill time
- disk space
- error notification count
- billing status

## Offboarding

1. Confirm operator request and authority.
2. Export CSV data.
3. Create final backup.
4. Deliver export/backup through agreed secure channel.
5. Stop bot.
6. Revoke bot token if needed.
7. Mark tenant inactive.
8. Delete or retain data according to contract.
