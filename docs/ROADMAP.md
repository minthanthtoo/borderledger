# Roadmap: From Working Ledger to Business

Status date: 2026-05-31

## The final picture (one sentence)

> A managed, Telegram-first settlement ledger that catches money errors for
> cross-border FX operators — sold as a hosted single-tenant instance per
> operator, defensible long-term by cross-operator settlement confirmation.

**Operating model: managed single-tenant.** One isolated container + DB per
operator. This is the load-bearing decision.

## Why managed single-tenant (the core tension)

Three forces conflict — trust, billing leverage, and the moat:

- **Pure self-host** maximizes trust but kills billing leverage and kills the
  data moat.
- **Multi-tenant shared DB** is cheap to run but maximizes the regulatory and
  trust exposure we are deliberately avoiding.
- **Managed single-tenant** is the only option that keeps all three: the "your
  data is yours" trust story, billing/update control, and — critically — the
  only durable moat available: **cross-operator settlement confirmation** (when
  Operator A and partner B are both customers, a settlement A confirms
  auto-reconciles for B). Self-host cannot do this.

## Regulatory line is a feature, not a disclaimer

Records-only, no custody, no payment execution, operator-owned **exportable**
data, daily **backup**, and an explicit ToS must be *built* before taking the
first dollar. FATF lists Myanmar high-risk; BoT/CBM require licensing for FX
transactions. We are back-office records software, never a money mover.

---

## Feature gap analysis

Grounded in the current code. Sorted by path-to-revenue, not by interest.

| # | Gap | State | Why it gates revenue | Priority |
|---|-----|-------|----------------------|----------|
| 1 | `/report` daily summary (deals + balances + margin) | Built locally | Daily-value habit hook; no report = no daily open = churn | P0 |
| 2 | P&L / margin per deal | Built locally via `cost_rate=` | Margin is the operator's #1 emotional metric | P0 |
| 3 | Reconciliation alerts (pending >Nh, duplicate ref, balance drift) | Stale-pending, partner backlog, duplicate screenshot, duplicate transaction alerts built | The willingness-to-pay. "It caught a 2M MMK mistake" | P0 |
| 4 | Backup + CSV export | Built locally with restore drill, manifests, and retention pruning | Trust blocker + "your data is yours" promise | P0 |
| 5 | Deployment + billing (container-per-operator, Stripe/manual, ToS) | Docker/Compose skeleton, healthcheck, and billing suspension guard built; payment collection still unresolved | No way to onboard or charge — no revenue without it | P0 |
| 6 | Guided onboarding (first-run seeding, setup checklist) | Built locally via `/setup` and `/setup seed` | Non-coder can't reach first txn alone | P1 |
| 7 | "Who owes whom" direction labels | Built locally | Operator can't read partner net positions; ~1hr fix | P1 |
| 8 | Edit / void / correct a transaction | Status transitions only | Operators fat-finger amounts constantly | P1 |
| 9 | Proactive notifications (push, not pull) | Optional scheduled report/alert/backup hooks built | Passive bot = low engagement; alerts drive retention | P1 |
| 10 | DB integrity (enum CHECK, migrations, concurrency test) | Local v6 migration runner, CHECK constraints, and sequence-backed refs built/tested | Money software needs hard invariants before scale | P2 |
| 11 | Multi-corridor / generalized pairs (USDT, SGD, MY↔MM) | THB/MMK only | Expansion lever — after MM↔TH is proven | P2 |
| 12 | Semi-automated rate sourcing | 100% manual → staleness persists | Reduces stale-rate failure mode; informational-only | P2 |
| 13 | AI ops-analyst (NL queries, "which partner is slow") | None | Downstream of clean daily data; premature now | P3 |

**Need-to-fix (quality):** deploy-time migration orchestration, Docker build on
a running daemon, off-host backup storage, and live pilot UX feedback.

---

## Phased roadmap — each phase exits on a *proof*, not a feature count

### Phase A — Make it real (~2 wks)
**Goal: 1 operator survives 2 weeks of daily real flows.**
Build #1, #2, #7, #6 (report, P&L, owe-direction, guided setup). Recruit 1
design partner from existing dealer relationships; free, white-glove.
**Gate:** ≥10 real deals/day for 2 weeks with no manual data fixes by you.

### Phase B — Prove the value (~3 wks)
**Goal: reconciliation catches a real error.**
Build #3, #9, #4 (alerts, notifications, backup/export). Expand to 3 design
partners.
**Gate:** ≥1 real mistake caught per operator (logged); an operator says "I'd
pay for this."

### Phase C — Take the money (~2 wks)
**Goal: first revenue.**
Build #5 (managed deployment, billing, ToS/no-custody). Convert design partners
at a single **$99/mo Operator plan** (annual discount; pilots grandfathered for
testimonials).
**Gate:** ≥3 paying, money actually collected.

### Phase D — Make it repeatable (ongoing)
**Goal: 10 paying, churn <1/mo.**
Harden #8, #10. Document a <30-min onboarding runbook. Hand-to-hand acquisition
via operator referral (their counterparties are the next customers).
**Gate:** 10 paying, repeatable onboard, deployment not bottlenecked on you.

### Phase E — Activate the moat
Cross-operator settlement confirmation between two managed instances. The only
thing that makes this not-a-spreadsheet long-term. Then expansion: #11
corridors, #12 rate feed, #13 AI.

> Pricing tiers ($19 / $99 / $299) are deferred to Phase D+. One plan until 10
> customers — don't segment before you have usage data.

---

## Second-order effects to watch

- **Managed hosting means you hold operators' books** — the trust mitigation
  *and* a regulatory surface. Build export (#4) before taking the first dollar
  or the "your data is yours" promise is empty.
- **Reconciliation alerts create support burden.** A false positive erodes
  trust faster than a true positive builds it. Tune conservative.
- **Referral acquisition compounds the moat.** An operator's counterparties are
  both the best leads and the network-effect nodes — Phase E rides Phase D's
  referrals. The acquisition motion and the moat are the same motion.

## Goal ladder (metrics)

- M0 — Working, verified software. **(done)**
- M1 — 1 design partner, real flows daily, 2 weeks. (Phase A)
- M2 — 3 partners, ≥1 real error caught each. (Phase B)
- M3 — ≥3 paying at $99/mo. First revenue. (Phase C)
- M4 — 10 paying, churn <1/mo, <30-min onboard. (Phase D)
- M5 — Cross-operator confirmation live. Moat activated. (Phase E)

## Next 7 days

1. Pick the design partner — one operator reachable this week.
2. Run a fake-day rehearsal: setup, rates, 10 deals, settle, alerts, backup, export.
3. Draft the one-line records-only / no-custody pilot agreement from `docs/TERMS.md`.
4. Validate D1 payment collection with the same operator before paid Phase C.
