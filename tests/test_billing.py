from __future__ import annotations

import unittest

from src.billing import billing_state, format_billing_state, suspended_message


class BillingTest(unittest.TestCase):
    def test_active_and_trial_allow_writes(self) -> None:
        self.assertTrue(billing_state("trial").allows_writes)
        self.assertTrue(billing_state("active").allows_writes)
        self.assertTrue(billing_state("overdue").allows_writes)

    def test_suspended_blocks_writes(self) -> None:
        state = billing_state("suspended", "operator", "2026-06-30")

        self.assertFalse(state.allows_writes)
        self.assertIn("Writes blocked", format_billing_state(state))
        self.assertIn("new ledger writes are blocked", suspended_message(state))

    def test_invalid_billing_status_fails_fast(self) -> None:
        with self.assertRaises(ValueError):
            billing_state("unknown")


if __name__ == "__main__":
    unittest.main()
