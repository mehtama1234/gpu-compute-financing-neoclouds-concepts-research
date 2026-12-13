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
2. **Direct assignment vs. silent sub-participation** — silent sub-participants share economic loss while holding `0.0%` direct vote at the borrower table (`lab09`).
3. **Majority waiver asymmetry** — a `60.0%` lead bank vote can grant a covenant waiver over objection, creating `$27.75M` in extra loss for a silent participant in the modeled delay scenario (`lab09`).
4. **Delayed-Draw Term Loans (DDTL) & Lender’s Technical Advisor (LTA) gates** — paying a 90-day undrawn fee (`$476,712`) instead of lump-sum idle interest (`$8,020,684`) saves `$7.54M` on a `$725M` facility, while LTA serial-number checks prevent `$241.67M` in stranded debt when a build slips past the buyer’s cutoff (`lab10`).

### Open Research Problems
- **Incentive-aligned syndicate governance:** Designing pass-through voting and sacred-right carve-outs so silent backers are not exposed to uncompensated maturity extensions or collateral waivers.
- **Cryptographic rack-to-wire verification:** Linking physical rack serial numbers, power-on telemetry, and signed LTA inspections directly to automated draw authorization without manual spreadsheet lag.

### Verified Solution Approaches
- **Direct lender-of-record assignment or binding sub-participant veto clauses (`lab09`):** Require direct assignment or written consent rights over collateral releases and maturity extensions before funding.
- **Serial-gated DDTL release with independent LTA sign-off (`lab10`, `ComputeCredit OS`):** Hold every draw until power delivery, rack serial numbers, and non-breached offtake milestones are verified (`$0` stranded debt vs. `$241.67M` under quote-based draws).

---

## Pillar 3 — Hardware Generations, BOM Auditing & Economic Depreciation

### Subtopics
1. **Accounting book life vs. market resale curve** — straight-line 6-year schedules leave `$5.0M` on the books at year 3 while market resale falls to `$3.01M` (a `$1.99M` book-to-market gap on a `$10M` cluster in `lab02`).
2. **Peak economic LTV trap** — even on a 70% Day-1 loan with steady principal paydown, faster market depreciation pushes true economic LTV up to `93.5%` in year 2 (`lab02`).
3. **Bill-of-Materials (BOM) inflation** — a `12.5%` BOM overcharge on 64 nodes (`$20.16M` invoiced vs. `$17.92M` fair cost) silently raises true Day-1 LTV from `70.0%` to `78.7%` (`lab07`).
4. **Tier-1 OEM transferable warranties vs. custom unbranded builds** — transferable Tier-1 OEM support preserves `$9.86M` year-2 resale vs. `$6.81M` for custom no-warranty builds (`$3.05M` liquidity advantage in `lab07`).

### Open Research Problems
- **Cross-generation residual forecasting (Hopper → Blackwell → Rubin):** Separating training obsolescence from longer-lived inference utility when power density and cooling standards shift.
- **Secondary liquidity for liquid-cooled rack-scale systems:** Measuring teardown, shipping, and re-commissioning discounts on integrated liquid-cooled racks (`NVL72`) vs. air-cooled 8-GPU servers.

### Verified Solution Approaches
- **Front-loaded debt amortization (`lab02`):** Repay principal faster than market resale decay during years 1–3 so loan balances stay safely below used-hardware value.
- **Independent BOM audits & OEM warranty transfer covenants (`lab07`):** Audit component invoices against fair market price books before funding and mandate Tier-1 OEM transferable warranties.

---

## Pillar 4 — Neocloud Unit Economics, Perishable Hours & Compute Price Indices

### Subtopics
1. **Perishable compute hours vs. continuous fixed meters** — an empty GPU-hour vanishes forever while debt, power, and hosting bills run every day (`$1.565M/mo` fixed meter on 1,024 H100s in `lab03`).
2. **The ~70% utilization breakeven cliff** — slipping from `85%` to `55%` utilization flips monthly cash flow from `+$341k` to `-$332k` (a `$673k/mo` swing) without changing hourly prices (`lab03`).
3. **Paper Adjusted EBITDA vs. mandatory cash interest** — high operating margins before interest can still bleed cash once debt service is paid.
4. **Thin-market compute indices & manipulation risk** — live GPU price indices have seen `-10.77%` restatements and revisions on `83.1%` of days; in a thin 1-hour window, `$480` of overpaying lifts an uncapped VWAP by `5.71%` (`lab08`).

### Open Research Problems
- **Institutional-grade, manipulation-resistant compute oracles (`Open Gate #5`):** Building an offline-verifiable price index backed by permissioned, provenance-linked, arm’s-length transactions rather than scraped list quotes.
- **Hybrid own-baseline + rent-peak capacity optimization:** Finding the exact split between owned base hardware and rented burst compute under uncertain AI demand curves.

### Verified Solution Approaches
- **Multi-year take-or-pay baseline contracts + debt-service reserves (`lab03`):** Transfer idle-hour risk to creditworthy buyers and hold liquid reserves sized to fixed monthly meters.
- **Participant share-capped VWAP governance (`lab08`):** Cap any single participant at `10%` of window weight (cutting manipulation lift from `5.71%` down to `2.0%`) and record full source permission & withdrawal history.

---

## Pillar 5 — Colocation Power, Schedule Slippage & Landlord Step-In Rights

### Subtopics
1. **Colocation license vs. statutory real-estate lease** — hosting agreements are service licenses without statutory tenant protections (`theme-5.html`).
2. **Provider liability caps** — standard hosting caps limit provider payouts to ~3 months of fees (`$0.9M` on `$25M` of hardware, leaving a `$24.1M` gap on the owner in `theme-2.html`).
3. **Substation & Ready-for-Service (RFS) schedule slippage** — a 45-day slip pushes RFS from `120` to `165` days, breaching a `150`-day buyer cancellation cutoff and burning `+$1.57M` in extra pre-revenue carry (`lab05`).
4. **Tri-party landlord step-in agreements & warm backup operators** — keeping power and cooling on during borrower default lifts net recovery on a `$100M` loan from `$45.0M` (`45.0%` forced liquidation) to `$89.5M` (`89.5%`), a `+$44.5M` advantage (`lab12`).

### Open Research Problems
- **Standardized live recovery & warm-operator handoffs (`Open Gate #4`):** Running real tabletop drills with named colocation landlords, lenders, and backup operators to verify physical access, network handover, and billing continuity.
- **Grid-interconnection & transformer queue risk:** Quantifying tail delays in utility power delivery before loan commitment.

### Verified Solution Approaches
- **Milestone-buffered RFS covenants & liquidated-damages triggers (`lab05`):** Align loan draw dates and buyer cancellation cutoffs with realistic substation lead times.
- **Pre-signed landlord step-in rights + warm backup servicers (`lab12`):** Execute tri-party landlord consent and backup operator retainers before closing so power never shuts off in a default.

---

## Pillar 6 — Chip-Maker Backstops, Insurance Gaps & Bankruptcy Stay Recovery

### Subtopics
1. **Chip-maker demand backstops vs. resale guarantees** — signed support covers `$36B` of unsold capacity, up to `$3.5B` of rent guarantees, and a `$105B` campus cap, with **zero** signed agreements guaranteeing used-GPU resale prices (`theme-1.html`).
2. **Catastrophe percentage deductibles & coinsurance** — on a `$36M` cluster, a `2–5%` hurricane deductible leaves `$0.72M–$1.8M` with the owner, and a `10–15%` earthquake deductible leaves `$3.6M–$5.4M`; an `80%` coinsurance clause penalizes under-insured fleets (`theme-1.html`).
3. **Electronic Data Processing (EDP) property insurance vs. Residual Value Insurance (RVI)** — in a year-3 resale drop to `$3.0M` on a `$10M` fleet, physical EDP insurance and vendor capacity backstops both pay `$0.0M` (`$1.2M` lender loss), whereas a `$4.5M` RVI floor cuts net loss to `$0.05M` (`lab06`).
4. **Chapter 11 automatic stay (no Section 1110 aircraft safe harbor)** — unlike aircraft lenders who recover planes in 60 days, a `15`-month Chapter 11 stay slashes net GPU loan recovery from `88.0%` (2-month step-in) down to `56.6%`, adding `$9.41M` in delay-driven loss (`lab04`).

### Open Research Problems
- **Non-circular Residual Value Insurance pricing:** Underwriting independent used-GPU resale floors without tying insurer solvency to the same chip maker driving obsolescence.
- **Bankruptcy-remote collateral handover without Section 1110:** Structuring SPV ownership and tri-party step-in rights that survive contested Chapter 11 filings.

### Verified Solution Approaches
- **Separate RVI resale floors + cash deductible reserves (`lab06`):** Never treat a demand backstop or physical property policy as a resale floor; fund deductible reserves and independent RVI separately.
- **Pre-negotiated out-of-court step-in playbooks (`lab04`, `lab12`):** Prevent multi-quarter court stays by keeping collateral inside bankruptcy-remote SPVs with pre-signed landlord and backup-operator agreements.

---

## Open External Institutional Gates (Cannot Be Closed by Software Alone)

Software tests and deterministic Zero-GPU labs prove structural arithmetic and workflow continuity, **not** institutional adoption or market truth. Five external gates remain explicitly open:
1. Six authorized historical draw, delay, or waiver replays across two institutions.
2. A lender-approved live shadow workflow with repeat use or payment.
3. Written institution acceptance of production identity, access, key custody, audit, retention, backup/restore, and incident controls.
4. A completed partner recovery tabletop with named participants and real operating procedures.
5. An institution-used, offline-verifiable compute price oracle backed by permissioned, provenance-linked, independently reviewed arm’s-length sales.
