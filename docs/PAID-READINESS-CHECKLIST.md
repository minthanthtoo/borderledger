# Paid Readiness Checklist

Status date: 2026-06-24

## Verdict

Pilot-ready. Not broadly paid-SaaS-ready until every required item below is complete.

## Repo-Completable Items

- [x] Ledger lifecycle: create, paid, settle, cancel, dispute, correct.
- [x] Audit log for core mutations.
- [x] Daily report and P&L.
- [x] Partner positions.
- [x] Reconciliation alerts.
- [x] Backup, manifest, restore drill, and CSV export.
- [x] Billing status and write suspension guard.
- [x] Docker and healthcheck skeleton.
- [x] Privacy/data policy draft.
- [x] Managed tenant ops runbook.
- [x] Support and incident runbook.
- [x] Agent evaluation backlog.
- [x] Handler-level tests for high-risk Telegram callback and guided transaction paths.
- [x] Off-host backup mirror implementation via `REMOTE_BACKUP_DIR`.
- [x] Public `/track` abuse protection.
- [x] Tenant registry/provisioning script.
- [x] Dependency/security scan in CI.
- [x] Billing state audit/change log.

## External Blockers

- [ ] Legal review for terms, privacy, retention, and no-custody positioning.
- [ ] Hosting region decision.
- [ ] Secret manager or production secret storage selected.
- [ ] Off-host encrypted backup storage provisioned.
- [ ] External uptime/error monitoring provisioned.
- [ ] Support channel created and staffed.
- [ ] One real design partner recruited.
- [ ] Pilot runs for 2 weeks at 10+ real deals/day.
- [ ] At least one reconciliation alert catches a real operational issue or proves no issue during pilot.
- [ ] Payment collection method validated.
- [ ] First paid invoice collected.

## Minimum Before Charging A Real Customer

1. Legal/customer docs reviewed.
2. Managed deployment runbook exercised.
3. Off-host backup and restore test pass.
4. Health/error monitoring active.
5. Support channel live.
6. Billing collection/reinstatement process tested.
7. Operator completes pilot without founder fixing data manually.

## Hard Stop

Do not sell this as a regulated money movement, remittance, escrow, wallet, banking, or payment execution product. It is records-only treasury/settlement operations software.
