from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.change_billing_status import main as change_billing_main
from scripts.provision_tenant import main as provision_main


class OpsScriptsTest(unittest.TestCase):
    def test_provision_tenant_writes_env_and_registry_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch(
                "sys.argv",
                [
                    "provision_tenant.py",
                    "--tenant-id",
                    "desk-a",
                    "--operator-name",
                    "Desk A",
                    "--bot-token",
                    "token",
                    "--admin-ids",
                    "1",
                    "--staff-ids",
                    "1,2",
                    "--bot-username",
                    "desk_a_bot",
                    "--deployment-host",
                    "host-a",
                    "--support-contact",
                    "support@example.com",
                    "--base-dir",
                    tmp,
                ],
            ):
                provision_main()

            tenant_dir = Path(tmp) / "desk-a"
            self.assertTrue((tenant_dir / ".env").exists())
            registry = json.loads((Path(tmp) / "registry.json").read_text(encoding="utf-8"))
            entry = registry[0]
            self.assertEqual(entry["tenant_id"], "desk-a")
            self.assertEqual(entry["bot_username"], "desk_a_bot")
            self.assertEqual(entry["deployment_host"], "host-a")
            self.assertEqual(entry["admin_user_ids"], "1")
            self.assertEqual(entry["staff_user_ids"], "1,2")
            self.assertEqual(entry["support_contact"], "support@example.com")

    def test_provision_tenant_refuses_to_overwrite_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            argv = [
                "provision_tenant.py",
                "--tenant-id",
                "desk-a",
                "--operator-name",
                "Desk A",
                "--bot-token",
                "token",
                "--admin-ids",
                "1",
                "--staff-ids",
                "1",
                "--base-dir",
                tmp,
            ]
            with patch("sys.argv", argv):
                provision_main()
            with patch("sys.argv", argv):
                with self.assertRaises(SystemExit):
                    provision_main()

    def test_change_billing_status_updates_env_registry_and_audit_log(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch(
                "sys.argv",
                [
                    "provision_tenant.py",
                    "--tenant-id",
                    "desk-a",
                    "--operator-name",
                    "Desk A",
                    "--bot-token",
                    "token",
                    "--admin-ids",
                    "1",
                    "--staff-ids",
                    "1",
                    "--base-dir",
                    tmp,
                ],
            ):
                provision_main()
            tenant_dir = Path(tmp) / "desk-a"
            with patch(
                "sys.argv",
                [
                    "change_billing_status.py",
                    "--tenant-dir",
                    str(tenant_dir),
                    "--status",
                    "active",
                    "--actor",
                    "tester",
                    "--reason",
                    "paid",
                    "--period-end",
                    "2027-06-24",
                ],
            ):
                change_billing_main()

            env_text = (tenant_dir / ".env").read_text(encoding="utf-8")
            self.assertIn("BILLING_STATUS=active", env_text)
            registry = json.loads((Path(tmp) / "registry.json").read_text(encoding="utf-8"))
            self.assertEqual(registry[0]["billing_status"], "active")
            self.assertEqual(registry[0]["billing_period_end"], "2027-06-24")
            events = (tenant_dir / "billing_events.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(events), 1)


if __name__ == "__main__":
    unittest.main()
