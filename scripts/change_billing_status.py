from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path


ALLOWED_STATUSES = {"trial", "active", "overdue", "suspended"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Change tenant billing status with an audit log entry.")
    parser.add_argument("--tenant-dir", required=True)
    parser.add_argument("--status", required=True, choices=sorted(ALLOWED_STATUSES))
    parser.add_argument("--actor", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--period-end", default=None)
    args = parser.parse_args()

    tenant_dir = Path(args.tenant_dir)
    env_path = tenant_dir / ".env"
    if not env_path.exists():
        raise SystemExit(f"Missing tenant env file: {env_path}")

    values = read_env(env_path)
    before = {
        "status": values.get("BILLING_STATUS", "trial"),
        "period_end": values.get("BILLING_PERIOD_END", ""),
    }
    values["BILLING_STATUS"] = args.status
    if args.period_end is not None:
        values["BILLING_PERIOD_END"] = args.period_end
    write_env(env_path, values)
    sync_registry(tenant_dir, args.status, values.get("BILLING_PERIOD_END", ""))

    event = {
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "actor": args.actor,
        "reason": args.reason,
        "before": before,
        "after": {
            "status": values.get("BILLING_STATUS", "trial"),
            "period_end": values.get("BILLING_PERIOD_END", ""),
        },
    }
    audit_path = tenant_dir / "billing_events.jsonl"
    with audit_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, sort_keys=True) + "\n")
    print(f"Updated billing status: {before['status']} -> {args.status}")
    print(f"Audit log: {audit_path}")


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key] = value
    return values


def write_env(path: Path, values: dict[str, str]) -> None:
    path.write_text("\n".join(f"{key}={value}" for key, value in values.items()) + "\n", encoding="utf-8")


def sync_registry(tenant_dir: Path, status: str, period_end: str) -> None:
    registry_path = tenant_dir.parent / "registry.json"
    if not registry_path.exists():
        return
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    for entry in registry:
        if Path(entry.get("env_path", "")).resolve() == (tenant_dir / ".env").resolve():
            entry["billing_status"] = status
            entry["billing_period_end"] = period_end
            entry["billing_updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            break
    registry_path.write_text(json.dumps(registry, indent=2, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    main()
