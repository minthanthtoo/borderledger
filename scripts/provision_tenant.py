from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a BorderLedger tenant skeleton.")
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--operator-name", required=True)
    parser.add_argument("--bot-token", required=True)
    parser.add_argument("--admin-ids", required=True)
    parser.add_argument("--staff-ids", required=True)
    parser.add_argument("--ops-chat-id", default="")
    parser.add_argument("--region", default="manual")
    parser.add_argument("--bot-username", default="")
    parser.add_argument("--deployment-host", default="")
    parser.add_argument("--support-contact", default="")
    parser.add_argument("--base-dir", default="tenants")
    args = parser.parse_args()

    base_dir = Path(args.base_dir)
    tenant_dir = base_dir / args.tenant_id
    data_dir = tenant_dir / "data"
    backup_dir = data_dir / "backups"
    export_dir = data_dir / "exports"
    tenant_dir.mkdir(parents=True, exist_ok=True)
    backup_dir.mkdir(parents=True, exist_ok=True)
    export_dir.mkdir(parents=True, exist_ok=True)

    env_path = tenant_dir / ".env"
    if env_path.exists():
        raise SystemExit(f"Refusing to overwrite existing env: {env_path}")
    env_path.write_text(
        "\n".join(
            [
                f"TELEGRAM_BOT_TOKEN={args.bot_token}",
                f"ADMIN_USER_IDS={args.admin_ids}",
                f"STAFF_USER_IDS={args.staff_ids}",
                f"OPS_CHAT_ID={args.ops_chat_id}",
                f"DB_FILE={data_dir / 'ledger.db'}",
                "ALERT_PENDING_HOURS=24",
                "DAILY_REPORT_TIME=17:30",
                "ALERT_PUSH_INTERVAL_MINUTES=30",
                "BACKUP_PUSH_INTERVAL_HOURS=24",
                "BACKUP_RETENTION_DAYS=30",
                f"BACKUP_DIR={backup_dir}",
                "REMOTE_BACKUP_DIR=",
                f"EXPORT_DIR={export_dir}",
                "BILLING_STATUS=trial",
                "BILLING_PLAN=operator",
                "BILLING_PERIOD_END=",
                "",
            ]
        ),
        encoding="utf-8",
    )

    registry_path = base_dir / "registry.json"
    registry = []
    if registry_path.exists():
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
    registry.append(
        {
            "tenant_id": args.tenant_id,
            "operator_name": args.operator_name,
            "bot_username": args.bot_username,
            "region": args.region,
            "deployment_host": args.deployment_host,
            "env_path": str(env_path),
            "db_file": str(data_dir / "ledger.db"),
            "backup_dir": str(backup_dir),
            "remote_backup_dir": "",
            "export_dir": str(export_dir),
            "billing_status": "trial",
            "billing_plan": "operator",
            "billing_period_end": "",
            "admin_user_ids": args.admin_ids,
            "staff_user_ids": args.staff_ids,
            "support_contact": args.support_contact,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "last_migration_version": None,
            "last_backup_at": None,
            "last_restore_drill_at": None,
        }
    )
    registry_path.write_text(json.dumps(registry, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Created tenant skeleton: {tenant_dir}")
    print(f"Registry updated: {registry_path}")


if __name__ == "__main__":
    main()
