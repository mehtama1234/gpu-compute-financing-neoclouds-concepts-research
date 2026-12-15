# gpu-compute-financing-neoclouds-concepts-research — Collection: research

> Auto-compiled by Signal-Desk Backfill Engine (`2026-12-15`) | Files: 1

## Source: `research/sota-taxonomy-and-research-map.md`

# State of the Field: Complete Taxonomy, Open Research Problems, and Solution Approaches

> **Domain:** GPU Compute Financing, Neocloud Credit, and Hardware-Backed Infrastructure
> **Status:** Evidence-pinned field map (`draft_awaiting_meaning_review` across all 12 MML concept packets; 5 external institutional gates remain explicitly open).
> **Primary Evidence:** 13 pinned primary sources in `raw-material/frontier-sources/`, 12 deep surveys in `research/deep-surveys/`, 12 validated MML + Why-Ladder packets in `mml/`, and 12 deterministic Zero-GPU labs (`lab01`–`lab12`) in `labs/`.

---

## Executive Map (6 Pillars · 24 Subtopics · 12 Open Research Problems · 12 Solution Approaches)

| Pillar | Core Question | Fundamental Limit | Deterministic Labs | Deep Pages |
| --- | --- | --- | --- | --- |
| **1. Capital Structure, SPVs & Credit Pricing** | Why does the buyer’s credit rating set both the interest rate and down-payment cushion? | `information` / `boundary_constraint` | `lab01`, `lab11` | `theme-6.html`, `wave-2.html` |
| **2. Syndication, Voting & Serial-Gated DDTLs** | Who holds the waiver vote, and how do lenders stop cash from entering a delayed build? | `incentive_or_proxy_gap` / `feedback_or_delay` | `lab09`, `lab10` | `wave-2.html`, `learn.html` |
| **3. Hardware Generations, BOM & Depreciation** | Why do book values stay high while market resale prices drop sharply after new chip launches? | `sample_support` / `boundary_constraint` | `lab02`, `lab07` | `theme-2.html`, `learn.html` |
| **4. Neocloud Unit Economics & Price Indices** | Why does a small drop in usage flip a debt-funded room negative, and why can thin indices be moved cheaply? | `waiting_or_movement` / `information` | `lab03`, `lab08` | `theme-3.html`, `learn.html` |
| **5. Colocation Power, Delays & Landlord Step-In** | Why does a landlord’s door-key agreement matter more than the GPUs when an operator defaults? | `waiting_or_movement` / `boundary_constraint` | `lab05`, `lab12` | `theme-5.html`, `wave-2.html` |
| **6. Vendor Backstops, Insurance & Bankruptcy Stay** | What do chip-maker support and property policies leave uncovered when resale crashes or courts freeze assets? | `incentive_or_proxy_gap` / `feedback_or_delay` | `lab04`, `lab06` | `theme-1.html`, `theme-4.html` |

---

## Pillar 1 — Capital Structure, Ring-Fenced SPVs & Offtaker Credit Pricing

### Subtopics
1. **Ring-fenced Special Purpose Vehicles (SPVs) vs. parent corporate debt** — isolating one signed contract and cluster from the rest of an operator’s balance sheet (`6.5%` SPV IG rate vs. `12.75%` private credit and `14.04%` parent unsecured yield in `lab01`).
2. **Take-or-pay contracts vs. spot compute cash flows** — how delivery-cancellation clauses drop Debt Service Coverage Ratio (DSCR) from `1.29x` down to `0.58x` (`lab01`).
3. **2023→2026 spread compression & offtaker credit tiers** — investment-grade spreads compressed by `737 bps` (`6.36%` all-in vs. `8.73%` for weaker buyers, a `237 bps` or `$2.37M/yr` penalty per `$100M` in `lab11`).
4. **Advance rates, equity cushions & rated GPU ABS** — upfront equity jumps from `$20M` (80% advance for IG buyers) to `$50M` (50% advance for weaker buyers) on a `$100M` cluster (`lab11`).

### Open Research Problems
- **Unrated AI-lab credit modeling:** How to price multi-year renewal and default risk for fast-growing AI labs that lack public credit ratings or long operating histories.
- **Correlated hyperscaler concentration:** How to size portfolio-level exposure when two or three cloud buyers back the majority of rated SPV and ABS tranches.

### Verified Solution Approaches
- **Bankruptcy-remote SPV lockboxes + DSCR cash sweeps (`lab01`):** Route tenant payments directly to a lender-controlled account before the operator touches excess cash, saving `$11.25M` vs. private credit and `$13.57M` vs. parent unsecured debt per `$100M`.
- **Credit-tier advance-rate haircuts & evidence-linked underwriting (`lab11`, `ComputeCredit OS`):** Tie loan-to-value limits directly to verified buyer credit quality and pin every contract, permission, and draw record by SHA-256 digest.

---

## Pillar 2 — Loan Syndication, Voting Rights & Serial-Gated Draws (DDTLs)

### Subtopics
1. **Lead bank syndicates vs. non-bank participants** — banks hold `72.41%` of lead seats in tracked deals, while insurers hold `0` lead seats vs. `4` participant seats (`lab09`).
2. **Direct assignment vs. silent sub-participation** — silent sub-participants share economic l
