# Master Project Plan — Path to Done

Status date: 2026-05-31. Companion to `ROADMAP.md` (which covers the product
feature workstream and phase gates). This document covers everything else needed
to call the v1 business *done*, the open decisions that block execution, and the
risk register.

## Definition of done (v1 business)

A **repeatable** business, not just working software:

- 10 paying operators, churn <1/month (= roadmap milestone M4)
- Onboarding <30 min, not bottlenecked on the founder
- Operators' data is safe (backup + restore drill passed) and exportable
- Legally positioned (records-only ToS live, no custody, reviewed)
- A working way to **collect** recurring payment (see Decision D1)
- Supportable (runbook + channel) and observable (monitoring on managed infra)

Anything past this (corridors, AI, content marketing) is growth, not v1.

## The 8 workstreams

The ROADMAP plans #1 (Product). The other seven are below, with current state
and the phase where each lands. Nothing should be orphaned.

| # | Workstream | Current state | Needed | Phase |
|---|-----------|---------------|--------|-------|
| 1 | **Product / features** | Ledger + rates built | See ROADMAP gap table | A–E |
| 2 | **Infra & deployment** | Docker/Compose skeleton + healthcheck built | Automated provisioning, per-tenant secrets, multi-instance migration rollout, region choice | C |
| 3 | **Security** | Env-var user IDs; plaintext SQLite; staff-only `/status` | Secrets mgmt, encryption-at-rest for ledger DB, token security, staff/admin auth hardening, dependency scanning, rate limiting | B–C |
| 4 | **Data protection & DR** | Local backup + CSV export + restore drill + local retention built | Off-host backup storage, retention audit, managed restore runbook | B |
| 5 | **Compliance & legal** | Records-only stance in docs | ToS, privacy policy, no-custody framing, operator KYC (who you sell to), documented AML stance, data residency | C (before first dollar) |
| 6 | **Billing & revenue ops** | Env-based billing state + suspension guard built | Payment collection mechanism (D1), invoicing, dunning, plan mgmt, refunds | C |
| 7 | **GTM & distribution** | None | Design-partner motion (A/B), referral loop (D), authority/content (post-M4). Acquisition is the top risk per both strategy reviews | A, B, D |
| 8 | **QA & reliability** | Unit tests for rates, ledger, onboarding, backup/export, alerts; basic startup/error Telegram notifications | Integration tests, external uptime monitoring, SLA for managed | C, ongoing |
| 9 | **Support & success** | None | Onboarding runbook, support channel, SLA, churn-save play | D |

## Open decisions (resolve before the dependent phase)

**D1 — How to collect payment from banking-restricted operators. (Highest, blocks C.)**
Billing the exact people for whom cross-border payment is hard is a structural
problem, not an afterthought. Options: USDT/crypto subscription; annual prepay
through the corridors they already use; charge the Thailand/Singapore side of
the operator; regional reseller. **Recommend:** accept **USDT + annual prepay** —
it dogfoods the corridor and sidesteps card rails. The v1 manual collection
workflow is documented in `docs/BILLING-COLLECTION.md`; implementation still
needs real invoice/payment operations outside the bot.

**D2 — Hosting region / provider. (Blocks C.)** Recommend **Singapore**: low SEA
latency, jurisdictional neutrality, MAS-credible for the "regulated-adjacent"
positioning.

**D3 — Managed-only vs offer self-host. (Blocks pricing.)** Recommend
**managed-only** for the first 10; self-host as a priced **enterprise** option
later (it kills the moat, so price it to compensate).

**D4 — Telemetry vs the "your data is yours" promise. (Blocks B.)** Recommend
**metadata-only** (counts, timings, error rates) — never transaction contents.
State it explicitly in the ToS so the trust promise and the analytics coexist.

**D5 — Schema migration across many single-tenant DBs. (Partially resolved.)**
A local schema migration runner now exists, with v6 SQLite `CHECK` constraints
and sequence-backed transaction refs for core ledger invariants. The remaining
scale blocker is deploy-time orchestration: every managed operator instance must
run and report migrations successfully during rollout.

## Risk register

| Risk | Severity | Mitigation |
|------|----------|-----------|
| Regulatory reclassification as money transmitter | Highest | Records-only, no custody, no payment execution; legal review before Phase C |
| Can't collect payment from operators | High | Decision D1 (USDT + annual prepay) |
| Trust / data sensitivity → operators won't adopt | High | Managed isolation + encryption-at-rest + export + metadata-only telemetry |
| Data loss of an operator's books | High impact | Automated backup + tested restore drill (workstream 4) |
| Founder bottleneck on onboarding/support | Medium | Provisioning automation + runbook (workstreams 2, 9) |
| Customer concentration | Medium | Referral-driven diversification (workstream 7) |
| False-positive reconciliation alerts erode trust | Medium | Tune conservative; measure precision before expanding rules |

## Phase × workstream coverage

- **Phase A:** WS1 (report, P&L, owe-labels, onboarding), WS7 (recruit 1 partner)
- **Phase B:** WS1 (alerts, notifications), WS3 (security baseline), WS4 (backup/export), WS7 (3 partners), resolve D4
- **Phase C:** WS2 (deploy), WS5 (legal/ToS), WS6 (billing), WS8 (QA/monitoring), resolve D1/D2/D3
- **Phase D:** WS1 (edit/void, hardening), WS7 (referral loop), WS9 (support), resolve D5
- **Phase E:** WS1 (cross-operator confirmation = moat), then corridors/AI

## Deliberately NOT planned yet

Per "don't plan past the gate": detailed specs for Phase B–E *features*, the AI
layer, and multi-corridor schema are intentionally deferred until the prior gate
clears and real usage data informs them. This is a choice, not an omission —
over-specifying distant work before the design partner reveals reality is waste.

## Single highest-leverage next action

Build Phase A's daily-value features (`/report` + P&L) so the design partner has
a reason to open the bot daily — that is the only thing that makes Phase A's
gate (10 real deals/day for 2 weeks) achievable.
