# Ground Situation: MMK/THB

Date of initial study: 2026-05-31

## Practical Finding

For MMK/THB, a bot should not show a single generic converter rate. Published reference rates, CBM market rates, bank rates, and informal ground-market quotes can diverge materially.

The bot therefore stores and displays separate rate categories:

- `reference` - public converter / official reference style rate.
- `cbm` - Central Bank market trading rate when available.
- `bank` - bank cash or counter rate.
- `market` - admin-maintained ground-market quote.

## Initial Observations

On 2026-05-31, the latest publicly observed CBM page was dated 2026-05-29 and showed:

- THB reference cross rate near 64.49 MMK per THB.
- THB market trading rate near 112.33 MMK per THB.

MAB Bank's public FX page for 2026-05-29 showed THB cash and online trading quotes around:

- buy: 125.30 MMK per THB
- sell: 125.66 MMK per THB

Public international converters such as Wise showed values closer to the reference rate, around 64-65 MMK per THB.

## Product Constraint

The bot is informational only. It should avoid:

- trade matching
- escrow
- payment collection
- instructions for informal remittance
- promises that a listed rate is executable

All user-facing rate responses should include an indicative-rate disclaimer and update timestamp.
