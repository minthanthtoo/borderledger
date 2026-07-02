from __future__ import annotations

from dataclasses import dataclass


BILLING_STATUSES = {"trial", "active", "overdue", "suspended"}


@dataclass(frozen=True)
class BillingState:
    status: str
    plan: str
    period_end: str

    @property
    def allows_writes(self) -> bool:
        return self.status != "suspended"


def billing_state(status: str = "trial", plan: str = "operator", period_end: str = "") -> BillingState:
    normalized = status.strip().lower() or "trial"
    if normalized not in BILLING_STATUSES:
        raise ValueError(f"Billing status must be one of: {', '.join(sorted(BILLING_STATUSES))}")
    return BillingState(status=normalized, plan=plan.strip() or "operator", period_end=period_end.strip())


def format_billing_state(state: BillingState) -> str:
    text = f"Billing: {state.status}\nPlan: {state.plan}"
    if state.period_end:
        text += f"\nPeriod end: {state.period_end}"
    if state.status == "overdue":
        text += "\nWrites still allowed during grace period."
    if state.status == "suspended":
        text += "\nWrites blocked. Read, export, backup, and audit commands remain available."
    return text


def suspended_message(state: BillingState) -> str:
    return (
        f"Billing status is {state.status}; new ledger writes are blocked.\n"
        "Run /billing for status. Export and backup commands remain available."
    )
