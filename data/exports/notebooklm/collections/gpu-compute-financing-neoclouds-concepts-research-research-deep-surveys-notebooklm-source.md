# gpu-compute-financing-neoclouds-concepts-research — Collection: research-deep-surveys

> Auto-compiled by Signal-Desk Backfill Engine (`2026-12-21`) | Files: 12

## Source: `research/deep-surveys/bom-hardware-generations-and-oem-selection.md`

# Reading the parts bill, Ampere-to-Blackwell Economics, and OEM/ODM Supply Chains

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/05`, `09`, `18`, `29`, `30`; `raw-material/frontier-sources/state-of-ai-gpu-lifetime-2026.md`).

---

## 1. First-Principles Mechanism: Why "GPU Count" Is a Broken Unit of Financed servers
Underwriting an AI cluster by headline chip count ("512 H100s" or "256 B200s") ignores **~25% of the Bill of Materials (parts bill)** and **100% of the hosting, interconnect, and resale-available cash boundaries** (`05-gpu-residual-value-report-2026.txt`, `09-how-to-read-the-bom.txt`, `30-best-oems-for-gpu-servers.txt`):
- **parts bill Composition:** GPUs represent **~75% of a flagship server's parts bill**; DRAM retains value surprisingly well, whereas CPUs, NVMe storage, and networking switches depreciate into the teens or lower (`05-gpu-residual-value-report-2026.txt`).
- **Node Pricing Spread:** An 8x H100 node costs **$200,000–$300,000** bare-bones and up to **$400,000** fully configured with InfiniBand NICs, optics, switches, and storage; an 8x B200 liquid-cooled server (e.g., Dell XE9680L) runs **$500,000–$600,000**; a 72-GPU **GB200 NVL72** rack costs **~$3 million** (`18-private-credit-and-abs-for-gpus.txt`, `30-best-oems-for-gpu-servers.txt`).
- **Day-1 loan share Distortion:** A 10%–12.5% opaque parts bill markup across 64 nodes quietly inflates invoice price by $2M+, pushing a nominal 70% loan share of hardware value loan to ~79% true market loan share of hardware value before a single rack powers on. Furthermore, PO quotes typically expire in **30 days** due to volatile HBM/DRAM pricing (`03-gpu-financing-101.txt`).

---

## 2. Seven-Generation Architecture Evolution: Volta (2017) to Rubin (2026)
Matrix multiplications represent **80%–90%** of neural network training and inference compute (Ailon et al., 2025; `29-nvidia-gpus-ampere-to-blackwell.txt`). Yet headline TFLOPS (especially marketing "with-sparsity" 2:4 numbers rather than dense TFLOPS) mislead underwriters because **training** is bounded by dense Tensor Core throughput + NVLink/InfiniBand fabric, while **inference** is bounded by **HBM capacity + memory bandwidth** (since every generated token reads all model weights plus a growing **KV cache**).

### Verified SXM Dense Specification Table (`29-nvidia-gpus-ampere-to-blackwell.txt`)

| Metric (SXM Dense) | V100 (Volta, 2017) | A100 (Ampere, 2020) | H100 (Hopper, 2022) | H200 (Hopper, 2024) | B200 (Blackwell, 2025) | B300 (Blackwell Ultra, 2025) | R200 (Rubin, 2026) |
|---|---|---|---|---|---|---|---|
| **BF16 / FP16* TFLOPS** | 125* (FP16) | 312 | 989 | 989 | 2,250 | ~2,500 | 4,000 |
| **FP8 Tensor TFLOPS** | — | — | 1,979 | 1,979 | 4,500 | 5,000 | 17,500 |
| **FP4 Tensor TFLOPS** | — | — | — | — | 9,000 | 15,000 | **50,000** (TSMC 3nm) |
| **Memory Capacity** | 32 GB HBM2 | 80 GB HBM2e | 80 GB HBM3 | 141 GB HBM3e | 180 GB HBM3e | 288 GB HBM3e (12-hi) | 288 GB **HBM4** |
| **Memory Bandwidth** | 900 GB/s | 2.0 TB/s | 3.35 TB/s | **4.8 TB/s (+76%)** | 8.0 TB/s | 8.0 TB/s | **22.0 TB/s (~3x B300)** |
| **NVLink Bandwidth** | 300 GB/s | 600 GB/s | 900 GB/s | 900 GB/s | 1.8 TB/s (14.4/node) | 1.8 TB/s | **3.6 TB/s (NVLink 6)** |
| **Per-GPU TDP / 8-GPU Server** | 300 W | 400 W | 700 W (~10 kW) | 700 W (~10 kW) | 1,000 W (~13 kW; 1,200 W liq) | **1,400 W (liquid req.)** | Up to **600 kW/rack** |

### Four Architectural Jumps That Drive Financing & Resale Boundaries
1. **Precision Adoption Lag (3–4 Years):** Epoch AI's 272-model study shows new numeric formats take 3–4 years to dominate. BF16 solved FP16's 5-bit exponent instability; H100's **Transformer Engine** enabled FP8 (validated at frontier scale by DeepSeek-V3 in late 2024); Blackwell/Rubin shift inference to **FP4**.
2. **Multi-Die Packaging & Scale-Up Domains:** Blackwell fuses two dies across a **10 TB/s NV-HBI link** (208B transistors vs Hopper's 80B); Rubin Ultra (2027) moves to four dies + 1 TB HBM4e. Rack-scale **NVL72** unifies **72 GPUs in one coherent NVLink domain** (vs 8-GPU HGX nodes), while **MIG** (up to 7 isolated instances/GPU) underpins multi-tenant inference unit economics.
3. **SXM vs. PCIe Lock-In:** Starting with Blackwell, NVIDIA ships data-center chips almost exclusively in **SXM/HGX** (plus Grace Blackwell Arm+2xGPU modules with 900 GB/s link), ending the era of drop-in PCIe upgrades except for the RTX PR

## Source: `research/deep-surveys/colo-step-in-rights-and-backup-servicers.md`

# Deep Survey: Colocation Step-In Rights, Backup Servicers, and the GPU Loan Default Playbook

- **Primary Local Sources:**
  - `raw-material/frontier-sources/amcompute-default-playbook-and-step-in-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`
- **Fundamental Limit:** `boundary_constraint`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## 1. Why a First-Lien UCC-1 Alone Fails in Neocloud Default
A GPU cluster generates zero cash without continuous megawatt power, liquid cooling, network transit, a valid colocation lease, and live orchestration. Under **11 U.S.C. §362**, a borrower bankruptcy petition immediately imposes an automatic stay halting repossession, lockouts, and account sweeps—and unlike aircraft lenders under **11 U.S.C. §1110** (60-day return unless cured), GPU lenders have no statutory carve-out (`amcompute-default-playbook-and-step-in-2026-12.md`).

Empirical precedent from the 2022–2023 bitcoin-mining defaults (closest proxy, as no public GPU loan foreclosure auction was recorded through Oct 2026) demonstrates a sharp recovery bifurcation:
- **Kept financed servers operating:** **80–100% debt recovery** (Argo/NYDIG 100%, Core Scientific 2024 reorganization notes 80%; comparable to Moody's 1987–2008 defaulted bank loan average of 81%).
- **Repossessed or forced cash liquidation:** **37–65% debt recovery** (Core Scientific/NYDIG 2023 ~65%, Stronghold/NYDIG <59%, Bitfarms/BlockFi 37%), with Core Scientific equipment lenders waiting **6 weeks to 13 months** under bankruptcy stay.

## 2. Colocation Contract Traps & Tripartite Step-In Rights
Many colocation contracts grant the datacenter landlord a **UCC Article 9 security interest** over customer servers with a right to sell within ~3 weeks of cutting power for unpaid rent. Once the colo contract is signed, the landlord has little incentive to waive that lien.

Lenders therefore require a pre-closing tripartite **Financed servers Access Agreement (landlord waiver)** (precedent: Beau Se Jour / Foothill Capital SEC Ex. 10.10, 2003) that:
1. Waives the colocation provider's statutory/contractual landlord lien on financed GPUs.
2. Requires written default notice to the lender within **2 days** and **30 days** before lease termination.
3. Grants the lender cure rights to pay current colo invoices so power stays on, plus **120 days** post-stay occupation/removal at per diem rent.
4. Grants **step-in rights** to assume the colo contract or assign it to a named replacement operator without fresh borrower consent.

## 3. Warm Backup Operators, Escrowed Credentials, and DACA Routing
To keep a take-or-pay customer paying during borrower failure, lenders combine three pre-wired controls:
- **DACA (Deposit Account Control Agreement):** Customer wires payments directly into a lender-controlled account; a payment split routes debt service first before releasing operating surplus.
- **Named Backup Operator with escrowed credentials:** Pre-funded access to BMC/management controllers, network switches, and orchestration planes so the backup operator can instruct colo remote hands and preserve SLA uptime.
- **Contractual handover deadlines:** Sunrun Hera Portfolio 2015-A (SEC Ex. 10.2, 2017) makes a handover >**30 days** an event of default; CoreWeave / OpenAI MSA §10(c) (SEC Ex. 10.24, 2025) lets OpenAI require assignment to a substitute operator within **2 business days** of insolvency.

## 4. Worst-Case UCC Article 9 Liquidation & resale-price insurance Floor Discipline
If the customer defaults (30–45 day cure; Compute Default Protection pays up to 1 year; H100 spot rentals fell from >$8/hr in 2023 to $1–2/hr in Aug 2024) and the cluster must be liquidated:
- **UCC §9-610 / §9-612:** Commercially reasonable sale with >=10 days notice.
- **Verification & readiness:** Serial reconciliation against UCC-1 (note Dec 2025 Tricolor auto ABS fraud: $2.2B pledged vs. ~$1.4B real), **NIST SP 800-88 Rev 2** drive sanitization certificates, **NVIDIA DCGM** diagnostics (up to 2.25h per 8-GPU Hopper node), and **BIS May 13, 2025** export-control buyer screening.
- **resale-price insurance claims:** Residual value insurance pays the shortfall below the insured floor (e.g., 20% floor minus 5% sale = 15% claim) only if every maintenance and disposal requirement is satisfied.

## 5. Evidence Boundaries
Recovery percentages (37–65% vs. 80–100%) are drawn from 2022–2023 crypto-mining defaults and non-GPU securitizat

## Source: `research/deep-surveys/colocation-power-and-deployment-schedule-risk.md`

# Colocation Contracts, Power Delivery, and Deployment Schedule Risk

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/02`, `06`, `10`, `13`, `25`; `raw-material/frontier-sources/quinn-emanuel-ai-datacenter-litigation-2026.md`).

---

## 1. First-Principles Mechanism: Why a Colocation Contract Is a Revocable License, Not a Lease
Financial spreadsheets routinely treat data-center hosting as a mundane commercial real-estate lease. Review of private U.S. colocation Master Service Agreements (MSAs) reveals a radically different legal reality (`25-how-to-read-colocation-contracts.txt`): **a colocation contract explicitly disclaims any landlord-tenant relationship** and grants a revocable **services license**, leaving the GPU operator as a **licensee** with zero statutory tenant protections.

### Licensee vs. Real-Property Tenant Rights (`25-how-to-read-colocation-contracts.txt`)

| Action / Dispute | As a Colocation Licensee (Standard MSA) | As a Real-Property Tenant |
|---|---|---|
| **Entering your cage** | Provider can enter **at any time** for maintenance or any reason | Landlord restricted from entering without notice/cause |
| **Relocating your GPUs** | Provider can move racks on **5 calendar days' notice—or zero notice**—if replacement space is similar | Landlord cannot touch property without consent |
| **Eviction / Lockout** | Provider revokes license per contract terms, cuts power, changes access codes | Requires formal statutory eviction through courts |
| **Facility failure dispute** | Strictly limited to narrow SLA remedies written in MSA | Statutory rights to withhold rent or repair-and-deduct |

The attached **Service Order Form** locks in exact cabinet/cage counts, kW per rack, Mbps bandwidth, cross-connects, ASHRAE TC 9.9 thermal/humidity ranges, remote hands rates, and non-recurring setup fees.

---

## 2. Power Pricing Traps, Ratchets, and 80% Circuit Headroom
Power is the largest recurring operating cost in a dense GPU deployment (~55% of total colocation bill; racks pulling **40–120+ kW** vs 5–10 kW in legacy enterprise IT). Standard MSAs embed four compounding cost escalators (`25-how-to-read-colocation-contracts.txt`):
1. **CPI + Fixed Margin Escalators:** Common clauses apply **CPI + 2%** annual increases after month 12 even if wholesale electricity stays flat.
2. **Open-Ended Utility Pass-Throughs:** Providers pass through utility rate hikes immediately (or above a 2% cap). On a **2 MW deployment at $150/kW/month ($300,000/month)**, a 10% utility pass-through adds **$30,000/month ($360,000/year)**.
3. **5-Minute Peak Metering & Upward-Only Ratchets:** Providers meter power in **5-minute intervals**. Exceeding committed kW triggers overage charges; worse, many contracts **auto-ratchet** the committed power floor permanently upward if overages exceed 10% in any single month—the bill climbs and **never comes back down**.
4. **80% A/B Redundant Feed Limit:** On dual A/B power feeds, consumption cannot exceed **80% of either feed's rating** (so one feed can carry 100% if the other trips). Exceeding 80% voids the provider's outage liability and caps real rack density.

---

## 3. SLA Credits, 3-Month Liability Caps, and the $25M Exposure Gap
- **Asymmetric SLA Formulas:** Credit formulas vary by **~6x** for identical downtime—from *1 hour of fee credited per 15 minutes of outage* to *1 day of fee credited per hour of outage*. All reviewed MSAs cap total credits at **100% of the monthly fee for the affected circuit**, forbid rollover, and require ticket/written claims within **1–10 business days** or credits are forfeited. Credits never compensate for failed training runs or downstream customer SLA breaches.
- **3-Month Liability Cap vs. $25M Hardware:** Standard MSAs cap the colocation provider's **total cumulative liability at the fees paid in the preceding 3 months** and exclude all consequential damages under *"as-is / all faults"* disclaimers. On a $300k/month bill, the provider's maximum liability is **$900,000**—even if negligence destroys **$25,000,000 of GPU servers** (`25-how-to-read-colocation-contracts.txt`).
- **Mandatory Customer Insurance Shift:** MSAs mandate Commercial General Liability ($1M/occurrence + $1M umbrella), All-Risk Property at replacement cost, and Workers' Comp, naming the colo as **additional insured**, **primary**, with **30-day cancellation notice** and **waiver of subroga

## Source: `research/deep-surveys/compute-price-indices-and-market-risk.md`

# Compute Price Indices, Re-Leasing Risk, and Thin-Market Settlement

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/04`, `05`, `13`, `17`; `raw-material/frontier-sources/arxiv-2611-20242-markets-for-compute-and-inference.md`).

---

## 1. First-Principles Mechanism: Re-Leasing Risk & The Missing Price Oracle
Every GPU-backed loan or ABS faces a structural cliff the day its initial 2–5 year take-or-pay offtake expires or terminates early: **re-leasing risk** (`04-kbra-on-gpu-re-leasing-risk.txt`). As **KBRA's June 2026 research** (*AI Compute Financings: Evaluating Re-Leasing Risk for GPUs and TPUs*) defines it, the decisive credit question is *"not simply whether GPUs or TPUs remain physically functional,"* but *"whether customers would continue using the capacity at an attractive price."*

Even in the landmark **$29.6B Saturn Funding Trust** (SpaceX Vera Rubin NVL72 5-year triple-net hell-or-high-water finance lease, preliminary KBRA A-, Nov 16, 2026), KBRA emphasized that while lease payments are irrevocable under UCC § 2A-407 during the term, ratings must still weigh *"technological newer-chip price drops and uncertainty surrounding the realizable value of the GPU equipment"* once the contract ends.

To model re-leasing discounts, enforce dynamic Loan-to-Value (loan share of hardware value) margin calls, or settle compute-price hedges, lenders require a **clean, immutable, manipulation-resistant market price signal**. As of late 2026, that signal does not yet exist in settlement-grade form.

---

## 2. Empirical Audit of Live GPU Rental Indices (`arXiv:2611.20242`, Nov 15, 2026)
The November 2026 academic study *Markets for Compute and Inference: Structure, Financing, and Risk* (`arxiv-2611-20242-markets-for-compute-and-inference.md`) audited the three leading public/commercial GPU rental benchmarks alongside spot volatility tracked in `17-state-of-the-neoclouds-2026.md`:

| Benchmark Index | Methodology & Data Source | Live 2026 Readings & Volatility | Verified Structural Weaknesses (`arXiv:2611.20242`) |
|---|---|---|---|
| **Silicon Data** | Daily normalized rental offers across on-demand, interruptible, and reserved tiers | Tracks H100 compression from >$8/hr (2023) to $2.85–$3.50/hr (early 2026) | Normalization described **only in words** (no auditable formula); closed subscription data. |
| **Ornn (`OCPI`)** | Volume-weighted trimmed mean of **executed running rentals** over rolling 1-hour windows (excludes quotes/reserved); also publishes 4-lab token price index | `OCPI-B200` surged from **$2.31/hr** (early Mar 2026) to **$8.14/hr** (Sep 29, 2026) -> **$7.46/hr** (Oct 9, 2026); `H100` $2.79, `H200` $5.70 | **Severe retroactive revisions:** Between captures on Sep 23 and Nov 10, 2026, **143 of 172 overlapping daily values (83.1%) changed** by up to **5.6%**; token index publishes no methodology. |
| **GPU Rental Prices** | Free, chain-linked index covering **posted rate cards** only | Base 100.0 (Jul 5, 2026) -> 111.4 (Nov 12, 2026) | **Retroactive formula restatement:** On **Oct 26, 2026**, restated entire history after arithmetic mean of family medians drifted upward on round-trip moves—dropping that day's level from **122.96 to 109.72 (-10.77%)**. |
| **American Compute Rack Report (Resale)** | Arm's-length secondary-market **hardware sales** (76,775 transactions, 622,098 units; 1H 2025 = 100) | Stood at **75** in Aug 2026 (-12.3% MoM, -22.1% YoY); used H200 at $348.5k vs $340k new | Hardware resale and hourly rental **diverge for 12+ months** (`05-gpu-residual-value-report-2026.txt`, Ex. 15). |

---

## 3. The Two Opposite Manipulation Vectors (`arXiv:2611.20242`)
Financial contracts settling on an immature index fail via two opposite attack surfaces:
1. **Posted-Price (Rate-Card) Manipulation (Zero Cost):** A provider can shift a posted-price index **without executing a single transaction**, simply by editing rate cards on capacity it barely sells. Defending against rate-card noise requires **volume weighting** and strict **staleness filters**.
2. **Thin-Market Transaction Manipulation (Asymmetric Payoff):** A transaction-only index (like Ornn's 1-hour rolling window) requires real trades to move—yet in a **thin spot market**, executing a small loss-making rental trade (e.g., overpaying $0.60/hr across 800 GPU-hours = **$480 total cost**) can lift a 2,000-GPU-hour settlement window by **5.71%**, genera

## Source: `research/deep-surveys/default-recovery-and-bankruptcy-stay.md`

# Loan Defaults, Bankruptcy Automatic Stay, and Lender Recovery Mechanics

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/06`, `08`, `23`, `24`; `raw-material/frontier-sources/quinn-emanuel-ai-datacenter-litigation-2026.md`).

---

## 1. First-Principles Mechanism: Why GPU Lenders Have No "Section 1110" Fast Track
A persistent misconception in private credit is that a first-priority UCC-1 lien lets a lender walk into a data center on day 1 of default, unplug the GPUs, and liquidate them. U.S. bankruptcy law and physical data-center dependencies dismantle that assumption (`06-gpu-loan-default-playbook.txt`, `24-what-happens-if-a-neocloud-fails.txt`):

- **Statutory Automatic Stay (11 U.S.C. § 362):** Triggers automatically upon Chapter 11 filing with no court hearing. It immediately prohibits: (1) **self-help** (no remote shut-off, no server removal, no ordering the colocation provider to lock the cage); (2) **account sweeps** (no seizing operating cash without court approval); (3) **late lien perfection** (an unperfected UCC-1 cannot be fixed post-petition); and (4) **colocation lockouts** (the stay binds the facility too, keeping power energized).
- **No Aircraft-Style 60-Day Repossession Right:** Under **11 U.S.C. § 1110**, aircraft lenders get their planes back **60 days** after an airline files Chapter 11 unless the debtor cures. **GPU lenders have zero statutory equivalent.** True-lease rent begins at day 60 in Chapter 11 unless the court orders otherwise, whereas equipment loan lenders can remain stayed for over a year.
- **Adequate Protection Pays for Decline, Not Delay:** Under **11 U.S.C. § 361** and the Supreme Court precedent *United Savings Association of Texas v. Timbers of Inwood Forest Associates* (484 U.S. 365, 1988), an undersecured lender receives adequate protection only for proven post-petition **decline in financed servers value**—never for lost interest or the opportunity cost of delay (`06-gpu-loan-default-playbook.txt`). Hence the first rule of petition day: **order a petition-date appraisal immediately** to establish the baseline for adequate-protection motions.

---

## 2. Empirical Recovery Casebook (2022–2026): Keep Earning vs. Take Back the Metal
As of October 2026, there is **no public record of a GPU-backed loan being foreclosed and its GPUs auctioned** (`08-what-lenders-recover-when-gpu-loans-default.txt`). The **2022–2023 Bitcoin-mining credit bust** (~$4B of 2–3 year amortizing loans secured by serial-numbered compute machines in third-party hosting facilities) provides the closest empirical laboratory—where the Hashrate Index ASIC Price Index plunged **85%** in 2022 ($101.04/TH -> $14.88/TH) as hashprice collapsed from $0.41 to $0.056/TH/day.

### Verified Recovery Ledger (`08-what-lenders-recover-when-gpu-loans-default.txt`)

| Case | Debt Exposure | Resolution Path | Verified Lender Recovery | Key Lesson |
|---|---|---|---|---|
| **Argo / NYDIG (2022)** | ~$84M | Argo sold Helios site to Galaxy ($65M) + $35M Galaxy loan; repaid Aug 2024 | **100%** | Monetizing energized power/site saved principal |
| **Greenidge / NYDIG (2023)** | ~$76M | NYDIG took 2.8 EH/s for $59M relief and **paid Greenidge to keep hosting them**; SC site transfer cleared balance | **Repaid in kind (machines kept earning)** | Keeping machines energized beats pulling racks |
| **Core Scientific Lenders (2024)** | ~$224M equipment debt ($836M total Ch. 11) | Stopped paying Oct 26, 2022; filed Dec 21, 2022; emerged Jan 23, 2024 (**~15 months**). Lenders took new 5-yr notes (13% PIK / 10% cash) or equity | **80%** (notes) or **equity upside** (sites pivoted to CoreWeave AI leases; $9B takeover offer rejected Oct 2025) | Patience + energized sites beat fire-sale liquidation |
| **Core Scientific / NYDIG (2023)** | $38.6M (27,403 miners) | Negotiated return of machines (~6 weeks) to extinguish loan | **~65%** (~$25M replacement value) | Early return avoided 13-mo stay, still took 35% discount |
| **Stronghold / NYDIG (2022)** | $67.4M (26,200 miners) | Machines handed back (Aug–Oct 2022) | **<59%** (<$40M replacement value) | Handback into falling market locks in steep loss |
| **Bitfarms / BlockFi (2023)** | $21M remaining (of $32M) | Distressed lender (BlockFi in Ch. 11) took quick cash payoff | **37%** ($7.75M cash) | Forced cash exit at bottom destroys principal |
| **IREN separate company boxes / NYDIG (2022–20

## Source: `research/deep-surveys/delayed-draw-term-loans-and-covenants.md`

# Deep Survey: Delayed-Draw Term Loans (staged draw loans), outside inspector Gates, and Loan rules in GPU Facilities

- **Primary Local Sources:**
  - `raw-material/frontier-sources/amcompute-ddtl-covenants-lta-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-debt-pricing-2026-12.md`
- **Fundamental Limit:** `feedback_or_delay`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## 1. Why GPU Facilities Use Delayed-Draw Term Loans (staged draw loans)
GPU clusters are not delivered in one lump sum: racks arrive in staged OEM slices tied to colocation power energization and liquid-cooling commissioning. A staged draw loan lets the separate company box draw debt slice-by-slice over an availability period instead of paying full interest on idle cash before servers arrive (`amcompute-ddtl-covenants-lta-2026-12.md`).
- **Commitment / undrawn fees:** Borrowers pay an unused commitment fee while slices await delivery—e.g., **0.20% rising to 0.40% after 6 months** on DigitalOcean's Sep 2026 $725M facility, and **0.25%–0.50%** across CoreWeave staged draw loans (`amcompute-gpu-loan-syndication-2026-12.md`).
- **Bridge step-ups:** Short-term staged draw loan bridges enforce takeout discipline through scheduled margin step-ups—e.g., Core Scientific's Nov 2026 $1.1B staged draw loan (Term SOFR + 3.50% with step-ups from day 90) and Nebius's Oct 2026 $3.5B bridge (Term SOFR + 2.75%, stepping up 0.25% every 90 days to a 3.50% cap) (`amcompute-gpu-debt-pricing-2026-12.md`).

## 2. The Feedback & Delay Trap: Quote-Based Draws vs. Serial-Gated Draws
Over one-third of 110 data center projects due in 2025 missed their target dates, and GPUs represent roughly **77% of a cluster's bill of materials (parts bill)** (`amcompute-ddtl-covenants-lta-2026-12.md`). Because BOMs can change right up to delivery—and building-only independent engineer reports often ignore server pricing (one reviewed quote priced GPU boards at 2.8x market)—releasing a staged draw loan draw against a pre-delivery quote creates an immediate feedback failure:
- Cash leaves the syndicate before verified financed servers exists on site.
- If energization or burn-in slips past the customer's ready-for-service **30–45 day cure window**, the customer can terminate the contract, stranding already-drawn debt.

**Lender's Technical Advisor (outside inspector) Draw Controls:**
1. **Pre-close:** Written energization schedule uniting hardware allocation, colo power date, and customer ready-for-service date; hardware priced separately from non-financed servers freight/support/installation.
2. **Per-slice draw gate:** Release cash only against servers physically received and installed, matched by serial number to OEM invoices and the UCC-1 schedule.
3. **Witnessed acceptance:** Sustained full-load burn-in (**24–72 hours**) listing tested serials, witnessed and signed by a named independent party and aligned to the customer's acceptance test.

## 3. Financial & Use-of-Proceeds Loan rules
- **Strict hardware-only use of proceeds:** Loan rules prohibit using loan proceeds for opex (salaries, admin, insurance, software) because opex creates no seizable financed servers. In American Compute's 1,024-GPU B200 model ($79M capex, 70% loan share of hardware value), hardware equity + 3% origination + $2.5M colo/storage/closing requires **$27.8M at close** plus **~$10M operating-loss equity buffer** (~$38M total equity).
- **cash coming in vs. debt due & DSRA:** Minimum cash coming in vs. debt due commonly **1.15x–1.25x**, paired with a closing Debt Service Reserve Account (DSRA) covering ~3 months of debt service.
- **Post-close loan share of hardware value & lien monitoring:** Quarterly equipment appraisals against the loan share of hardware value loan rule (ASIC prices dropped 85% in 2022, putting 70% loan share of hardware value mining loans underwater within months), serial-to-UCC-1 reconciliation, SLA uptime checks, and confirmation of zero unpaid power/colo invoices.

## 4. Evidence Boundaries
Specific loan rule thresholds (1.15x–1.25x cash coming in vs. debt due, 3-month DSRA, 24–72h burn-in) reflect market norms documented by American Compute rather than a single universal legal standard; individual SEC-filed credit agreements vary by sponsor and customer strength.

## Source: `research/deep-surveys/gpu-depreciation-and-residual-value-risk.md`

# GPU Depreciation, Useful Life vs Economic Newer-chip price drops, and Residual Value Risk

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/05`, `14`, `16`, `20`, `21`, `27`; `raw-material/frontier-sources/state-of-ai-gpu-lifetime-2026.md`, `hbs-meta-ai-datacenter-depreciation-2026.md`, `moduledge-neocloud-unit-economics-2026.md`, `quinn-emanuel-ai-datacenter-litigation-2026.md`, `arxiv-2611-20242-markets-for-compute-and-inference.md`).

---

## 1. First-Principles Mechanism: Two Competing Clocks & Three Stakeholder Perspectives
GPU financing became a standalone asset class only in **2023**, when investors began checking and pricing GPU servers separately from real-estate data center shells (`05-gpu-residual-value-report-2026.txt`). Every GPU cluster runs on two fundamentally distinct clocks:
1. **The Silicon / Accounting Clock (Physical & Book Life):** Silicon does not wear out mechanically like engines or turbines; with OEM warranties and third-party maintenance, a GPU generation can remain physically deployable for **up to 8 years** (`05-gpu-residual-value-report-2026.txt`). Major operators have consequently stretched straight-line accounting depreciation schedules:
   - **CoreWeave:** **6 years** (`16-the-neocloud-business-model.txt`, `state-of-ai-gpu-lifetime-2026.md`)
   - **Meta Platforms:** Extended from **4.0 to 5.5 years**, reducing 2025 depreciation expense by **$2.9 billion** (`hbs-meta-ai-datacenter-depreciation-2026.md`)
   - **Lambda:** **5 years**; **Nebius:** **4 years** (`16-the-neocloud-business-model.txt`)
   - *Earnings Distortion:* On a 10,000-GPU fleet (1,250 servers at $300k each), moving from a 4-year to a 6-year schedule cuts annual depreciation from $75k to $50k per server—boosting reported GAAP operating income by **$31 million per year** without changing cash flow by a single dollar (`16-the-neocloud-business-model.txt`).
2. **The Economic Newer-chip price drops Clock (Market Clearing Value):** As KBRA's June 2026 research frames it, the real credit question is *"not simply whether GPUs or TPUs remain physically functional,"* but *"whether customers would continue using the capacity at an attractive price."* Each NVIDIA architecture jump delivers **2x–3x performance** roughly every two years, compressing prior-generation resale values by **30%–60% within 12–18 months** of a new launch (`14-residual-value-insurance-primer.txt`) and compressing H100 hourly rentals from **>$8.00/hr in 2023** to **$2.85–$3.50/hr in early 2026** (-64% to -75%; `moduledge-neocloud-unit-economics-2026.md`).

### Why the Same Residual Number Means Completely Different Things to Three Parties (`05-gpu-residual-value-report-2026.txt`)

| Party | Role of Residual Value | What Happens When Residual Is Overbooked | Appropriate Band |
|---|---|---|---|
| **Lender (Debt)** | Worst-case recovery floor; sets advance rate (loan share of hardware value). Only hit when **default AND weak resale arrive together** (strongly correlated). | Mid-life loan share of hardware value climbs above 100%; principal impairment upon foreclosure. | Conservative-to-low-moderate |
| **Lessor (FMV Lease)** | Embedded in **every single deal** on day 1 (e.g., $30M booked residual lowers monthly rent on $100M gear from $3.33M to $2.5M). | Weak market **alone** (even with zero lessee default) causes immediate balance-sheet insolvency. Overbooked residuals kill lessors first. | **Most conservative** |
| **Equity Investor** | Optional exit upside (can lift project IRR from ~20% to ~35% on a $100M / $65M debt / $35M equity deal). | Lower realized IRR, no balance-sheet hole unless forced into default. | Moderate-to-upside |

---

## 2. Historical Warning: The 1979 IBM Mainframe Crash
The closest historical precedent to 2026 GPU leasing is **IBM System/370 leasing in 1979** (`05-gpu-residual-value-report-2026.txt`, `08-what-lenders-recover-when-gpu-loans-default.txt`):
- In 1979, **IBM controlled ~70% of the mainframe market** with wide gross margins; in 2026, **NVIDIA ships ~90% of data center GPUs at >70% gross margin**.
- Facing mounting competition and an *"overly healthy"* secondary market, IBM launched the **IBM 4300 series** delivering **4x performance per dollar** and slashing published entry mainframe pricing by **69%** ($233,900 -> $71,650) in a single announcement.
- Secondary-market values repriced overnight: **Itel** (which had written $1.

## Source: `research/deep-surveys/gpu-loan-spread-compression-and-rated-abs.md`

# Deep Survey: GPU Loan Spread Compression, Customer Ratings, and Rated ABS/Private Credit

- **Primary Local Sources:**
  - `raw-material/frontier-sources/amcompute-gpu-debt-pricing-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`
- **Fundamental Limit:** `information`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## 1. The 7.37 percentage points Spread Compression (2023–2026)
Across 13 floating-rate GPU loans (14 priced slices) since August 2023 (`amcompute-gpu-debt-pricing-2026-12.md`), margins over SOFR compressed dramatically as bank syndicates and rating agencies learned to check and price contracted hyperscaler cash flows separately from bare-metal neocloud risk:
- **Aug 2023 (CoreWeave staged draw loan 1.0, $2.3B):** SOFR + **9.62%** (14.92% all-in on day).
- **May 2024 (CoreWeave staged draw loan 2.0, $7.5B):** Split pricing inside one facility—SOFR + **6.00%** on investment-grade (IG) contracts vs. SOFR + **13.00%** on non-IG contracts.
- **Jul 2025 (CoreWeave staged draw loan 3.0, $2.6B, OpenAI):** SOFR + **4.00%**.
- **Mar–Aug 2026 (IG-backed bank syndicates):** CoreWeave staged draw loan 4.0 ($8.5B, Meta take-or-pay, Moody's A3 / DBRS A low) at SOFR + **2.25%** (5.90% fixed slice); IREN Microsoft staged draw loan ($1.54B, Fitch A / DBRS A low) at SOFR + **2.25%**; Nscale Ward County staged draw loan ($1.85B, Moody's Baa1) at SOFR + **2.375%**; Lambda TLB ($926M, Moody's Baa2) at SOFR + **3.00%**.

## 2. Customer Credit Quality Dominates Hardware Pricing
With FRBNY SOFR at **3.98%** (Nov 27, 2026), observed market medians separate cleanly by customer credit quality (`amcompute-gpu-debt-pricing-2026-12.md`):
- **IG-backed floating GPU loans (5 deals):** Range SOFR + 2.25–3.00%, median **SOFR + 2.375%** (**6.36% all-in**).
- **IG-backed fixed GPU loans (3 deals):** Range 5.90–6.78%, median **5.96%**.
- **Other-customer floating GPU loans (6 deals):** Range SOFR + 4.00–5.50%, median **SOFR + 4.75%** (**8.73% all-in**)—a **237.5 basis points (0.01%)** spread penalty for identical server financed servers.
- **No-IG fixed facilities / leases / vendor finance (6 deals):** Range 9.00–10.00%, median **9.505%**.
- **Onchain GPU loans (USD.AI, 17 deals, $0.2M–$98M):** Range 6.50–15.00%, median **12.00%**.

**Rating-through-the-customer:** CoreWeave staged draw loan 4.0 earned **Moody's A3**, six notches above CoreWeave's own **Ba3** corporate rating, because the separate company box isolates Meta's take-or-pay payments. Conversely, CoreWeave's own May/Aug 2026 staged draw loan 5.0/5.5 backed by non-IG customers rated **Ba2 / BB+** and priced at SOFR + 4.50%–5.50%.

## 3. Basel Slotting Advance Rates & Concentration Risk
Under American Compute's Customer Credit Score bands (`amcompute-gpu-debt-pricing-2026-12.md`):
- **BBB- / Baa3+ (Strong, <=0.15% 1-yr PD):** **75–80%** advance rate.
- **BB+ to BB (Good, 0.3–0.6% PD):** **65–75%** advance rate.
- **BB- to B+ (Satisfactory, 0.6–3% PD):** **55–65%** advance rate.
- **B to B- (Weak, 3–8% PD):** Up to **50%** advance rate; **CCC+ or below** is generally unbankable.

**Concentration caveat:** In October 2026 Offtake Tracker data, just three buyers—**Anthropic, Microsoft, and Meta**—accounted for roughly **three-quarters of disclosed GPU contract value**. Meanwhile, Stability AI's cloud suppliers forgave ~$100M in 2024 without repossessing hardware, underscoring that weak customers collapse contract value faster than hardware can be redeployed.

## 4. Evidence Boundaries
Observed 2026 pricing bands exclude upfront fees, OID (e.g., 98.5–99.5), and undrawn commitment fees, and represent public deal prints rather than executable lender quotes.
