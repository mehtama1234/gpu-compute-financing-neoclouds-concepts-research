# gpu-compute-financing-neoclouds-concepts-research — Collection: research-deep-surveys

> Auto-compiled by Signal-Desk Backfill Engine (`2026-12-07`) | Files: 8

## Source: `research/deep-surveys/bom-hardware-generations-and-oem-selection.md`

# Reading the BOM, Ampere-to-Blackwell Economics, and OEM/ODM Supply Chains

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/05`, `09`, `18`, `29`, `30`; `raw-material/frontier-sources/state-of-ai-gpu-lifetime-2026.md`).

---

## 1. First-Principles Mechanism: Why "GPU Count" Is a Broken Unit of Collateral
Underwriting an AI cluster by headline chip count ("512 H100s" or "256 B200s") ignores **~25% of the Bill of Materials (BOM)** and **100% of the hosting, interconnect, and resale-liquidity boundaries** (`05-gpu-residual-value-report-2026.txt`, `09-how-to-read-the-bom.txt`, `30-best-oems-for-gpu-servers.txt`):
- **BOM Composition:** GPUs represent **~75% of a flagship server's BOM**; DRAM retains value surprisingly well, whereas CPUs, NVMe storage, and networking switches depreciate into the teens or lower (`05-gpu-residual-value-report-2026.txt`).
- **Node Pricing Spread:** An 8x H100 node costs **$200,000–$300,000** bare-bones and up to **$400,000** fully configured with InfiniBand NICs, optics, switches, and storage; an 8x B200 liquid-cooled server (e.g., Dell XE9680L) runs **$500,000–$600,000**; a 72-GPU **GB200 NVL72** rack costs **~$3 million** (`18-private-credit-and-abs-for-gpus.txt`, `30-best-oems-for-gpu-servers.txt`).
- **Day-1 LTV Distortion:** A 10%–12.5% opaque BOM markup across 64 nodes quietly inflates invoice price by $2M+, pushing a nominal 70% LTV loan to ~79% true market LTV before a single rack powers on. Furthermore, PO quotes typically expire in **30 days** due to volatile HBM/DRAM pricing (`03-gpu-financing-101.txt`).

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
3. **SXM vs. PCIe Lock-In:** Starting with Blackwell, NVIDIA ships data-center chips almost exclusively in **SXM/HGX** (plus Grace Blackwell Arm+2xGPU modules with 900 GB/s link), ending the era of drop-in PCIe upgrades except for the RTX PRO 6000 Blackwell Server Edition.
4. **The Thermal Wall:** Legacy pre-2020 data centers support 5–10 kW/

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

Even in the landmark **$29.6B Saturn Funding Trust** (SpaceX Vera Rubin NVL72 5-year triple-net hell-or-high-water finance lease, preliminary KBRA A-, Nov 16, 2026), KBRA emphasized that while lease payments are irrevocable under UCC § 2A-407 during the term, ratings must still weigh *"technological obsolescence and uncertainty surrounding the realizable value of the GPU equipment"* once the contract ends.

To model re-leasing haircuts, enforce dynamic Loan-to-Value (LTV) margin calls, or settle compute-price hedges, lenders require a **clean, immutable, manipulation-resistant market price signal**. As of late 2026, that signal does not yet exist in settlement-grade form.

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
2. **Thin-Market Transaction Manipulation (Asymmetric Payoff):** A transaction-only index (like Ornn's 1-hour rolling window) requires real trades to move—yet in a **thin spot market**, executing a small loss-making rental trade (e.g., overpaying $0.60/hr across 800 GPU-hours = **$480 total cost**) can lift a 2,000-GPU-hour settlement window by **5.71%**, generating millions in avoided LTV margin 

## Source: `research/deep-surveys/default-recovery-and-bankruptcy-stay.md`

# Loan Defaults, Bankruptcy Automatic Stay, and Lender Recovery Mechanics

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/06`, `08`, `23`, `24`; `raw-material/frontier-sources/quinn-emanuel-ai-datacenter-litigation-2026.md`).

---

## 1. First-Principles Mechanism: Why GPU Lenders Have No "Section 1110" Fast Track
A persistent misconception in private credit is that a first-priority UCC-1 lien lets a lender walk into a data center on day 1 of default, unplug the GPUs, and liquidate them. U.S. bankruptcy law and physical data-center dependencies dismantle that assumption (`06-gpu-loan-default-playbook.txt`, `24-what-happens-if-a-neocloud-fails.txt`):

- **Statutory Automatic Stay (11 U.S.C. § 362):** Triggers automatically upon Chapter 11 filing with no court hearing. It immediately prohibits: (1) **self-help** (no remote shut-off, no server removal, no ordering the colocation provider to lock the cage); (2) **account sweeps** (no seizing operating cash without court approval); (3) **late lien perfection** (an unperfected UCC-1 cannot be fixed post-petition); and (4) **colocation lockouts** (the stay binds the facility too, keeping power energized).
- **No Aircraft-Style 60-Day Repossession Right:** Under **11 U.S.C. § 1110**, aircraft lenders get their planes back **60 days** after an airline files Chapter 11 unless the debtor cures. **GPU lenders have zero statutory equivalent.** True-lease rent begins at day 60 in Chapter 11 unless the court orders otherwise, whereas equipment loan lenders can remain stayed for over a year.
- **Adequate Protection Pays for Decline, Not Delay:** Under **11 U.S.C. § 361** and the Supreme Court precedent *United Savings Association of Texas v. Timbers of Inwood Forest Associates* (484 U.S. 365, 1988), an undersecured lender receives adequate protection only for proven post-petition **decline in collateral value**—never for lost interest or the opportunity cost of delay (`06-gpu-loan-default-playbook.txt`). Hence the first rule of petition day: **order a petition-date appraisal immediately** to establish the baseline for adequate-protection motions.

---

## 2. Empirical Recovery Casebook (2022–2026): Keep Earning vs. Take Back the Metal
As of October 2026, there is **no public record of a GPU-backed loan being foreclosed and its GPUs auctioned** (`08-what-lenders-recover-when-gpu-loans-default.txt`). The **2022–2023 Bitcoin-mining credit bust** (~$4B of 2–3 year amortizing loans secured by serial-numbered compute machines in third-party hosting facilities) provides the closest empirical laboratory—where the Hashrate Index ASIC Price Index plunged **85%** in 2022 ($101.04/TH -> $14.88/TH) as hashprice collapsed from $0.41 to $0.056/TH/day.

### Verified Recovery Ledger (`08-what-lenders-recover-when-gpu-loans-default.txt`)

| Case | Debt Exposure | Resolution Path | Verified Lender Recovery | Key Lesson |
|---|---|---|---|---|
| **Argo / NYDIG (2022)** | ~$84M | Argo sold Helios site to Galaxy ($65M) + $35M Galaxy loan; repaid Aug 2024 | **100%** | Monetizing energized power/site saved principal |
| **Greenidge / NYDIG (2023)** | ~$76M | NYDIG took 2.8 EH/s for $59M relief and **paid Greenidge to keep hosting them**; SC site transfer cleared balance | **Repaid in kind (machines kept earning)** | Keeping machines energized beats pulling racks |
| **Core Scientific Lenders (2024)** | ~$224M equipment debt ($836M total Ch. 11) | Stopped paying Oct 26, 2022; filed Dec 21, 2022; emerged Jan 23, 2024 (**~15 months**). Lenders took new 5-yr notes (13% PIK / 10% cash) or equity | **80%** (notes) or **equity upside** (sites pivoted to CoreWeave AI leases; $9B takeover offer rejected Oct 2025) | Patience + energized sites beat fire-sale liquidation |
| **Core Scientific / NYDIG (2023)** | $38.6M (27,403 miners) | Negotiated return of machines (~6 weeks) to extinguish loan | **~65%** (~$25M replacement value) | Early return avoided 13-mo stay, still took 35% haircut |
| **Stronghold / NYDIG (2022)** | $67.4M (26,200 miners) | Machines handed back (Aug–Oct 2022) | **<59%** (<$40M replacement value) | Handback into falling market locks in steep loss |
| **Bitfarms / BlockFi (2023)** | $21M remaining (of $32M) | Distressed lender (BlockFi in Ch. 11) took quick cash payoff | **37%** ($7.75M cash) | Forced cash exit at bottom destroys principal |
| **IREN SPVs / NYDIG (2022–2025)** | $107.8M across 3 

## Source: `research/deep-surveys/gpu-depreciation-and-residual-value-risk.md`

# GPU Depreciation, Useful Life vs Economic Obsolescence, and Residual Value Risk

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/05`, `14`, `16`, `20`, `21`, `27`; `raw-material/frontier-sources/state-of-ai-gpu-lifetime-2026.md`, `hbs-meta-ai-datacenter-depreciation-2026.md`, `moduledge-neocloud-unit-economics-2026.md`, `quinn-emanuel-ai-datacenter-litigation-2026.md`, `arxiv-2611-20242-markets-for-compute-and-inference.md`).

---

## 1. First-Principles Mechanism: Two Competing Clocks & Three Stakeholder Perspectives
GPU financing became a standalone asset class only in **2023**, when investors began underwriting GPU servers separately from real-estate data center shells (`05-gpu-residual-value-report-2026.txt`). Every GPU cluster runs on two fundamentally distinct clocks:
1. **The Silicon / Accounting Clock (Physical & Book Life):** Silicon does not wear out mechanically like engines or turbines; with OEM warranties and third-party maintenance, a GPU generation can remain physically deployable for **up to 8 years** (`05-gpu-residual-value-report-2026.txt`). Major operators have consequently stretched straight-line accounting depreciation schedules:
   - **CoreWeave:** **6 years** (`16-the-neocloud-business-model.txt`, `state-of-ai-gpu-lifetime-2026.md`)
   - **Meta Platforms:** Extended from **4.0 to 5.5 years**, reducing 2025 depreciation expense by **$2.9 billion** (`hbs-meta-ai-datacenter-depreciation-2026.md`)
   - **Lambda:** **5 years**; **Nebius:** **4 years** (`16-the-neocloud-business-model.txt`)
   - *Earnings Distortion:* On a 10,000-GPU fleet (1,250 servers at $300k each), moving from a 4-year to a 6-year schedule cuts annual depreciation from $75k to $50k per server—boosting reported GAAP operating income by **$31 million per year** without changing cash flow by a single dollar (`16-the-neocloud-business-model.txt`).
2. **The Economic Obsolescence Clock (Market Clearing Value):** As KBRA's June 2026 research frames it, the real credit question is *"not simply whether GPUs or TPUs remain physically functional,"* but *"whether customers would continue using the capacity at an attractive price."* Each NVIDIA architecture jump delivers **2x–3x performance** roughly every two years, compressing prior-generation resale values by **30%–60% within 12–18 months** of a new launch (`14-residual-value-insurance-primer.txt`) and compressing H100 hourly rentals from **>$8.00/hr in 2023** to **$2.85–$3.50/hr in early 2026** (-64% to -75%; `moduledge-neocloud-unit-economics-2026.md`).

### Why the Same Residual Number Means Completely Different Things to Three Parties (`05-gpu-residual-value-report-2026.txt`)

| Party | Role of Residual Value | What Happens When Residual Is Overbooked | Appropriate Band |
|---|---|---|---|
| **Lender (Debt)** | Worst-case recovery floor; sets advance rate (LTV). Only hit when **default AND weak resale arrive together** (strongly correlated). | Mid-life LTV climbs above 100%; principal impairment upon foreclosure. | Conservative-to-low-moderate |
| **Lessor (FMV Lease)** | Embedded in **every single deal** on day 1 (e.g., $30M booked residual lowers monthly rent on $100M gear from $3.33M to $2.5M). | Weak market **alone** (even with zero lessee default) causes immediate balance-sheet insolvency. Overbooked residuals kill lessors first. | **Most conservative** |
| **Equity Investor** | Optional exit upside (can lift project IRR from ~20% to ~35% on a $100M / $65M debt / $35M equity deal). | Lower realized IRR, no balance-sheet hole unless forced into default. | Moderate-to-upside |

---

## 2. Historical Warning: The 1979 IBM Mainframe Crash
The closest historical precedent to 2026 GPU leasing is **IBM System/370 leasing in 1979** (`05-gpu-residual-value-report-2026.txt`, `08-what-lenders-recover-when-gpu-loans-default.txt`):
- In 1979, **IBM controlled ~70% of the mainframe market** with wide gross margins; in 2026, **NVIDIA ships ~90% of data center GPUs at >70% gross margin**.
- Facing mounting competition and an *"overly healthy"* secondary market, IBM launched the **IBM 4300 series** delivering **4x performance per dollar** and slashing published entry mainframe pricing by **69%** ($233,900 -> $71,650) in a single announcement.
- Secondary-market values repriced overnight: **Itel** (which had written $1.7B of leases on IBM-compatible mainframes) lost **$443.3M** in 1979 owing $1.3

## Source: `research/deep-surveys/neocloud-unit-economics-and-utilization.md`

# Neocloud Business Models, Utilization Breakeven, and Own-vs-Rent TCO

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/16`, `17`, `27`, `28`; `raw-material/frontier-sources/moduledge-neocloud-unit-economics-2026.md`, `newmarketpitch-ai-infrastructure-debt-boom-2026.md`).

---

## 1. The 2026 Neocloud Landscape: 536 Operators Across 45 Countries
As of October 2026, **536 non-hyperscaler companies** sell GPU capacity across **45 home countries**, generating **over $25 billion in 2025 revenue** (~$9B in Q4 2025 alone, up 223% YoY; Synergy Research forecasts ~$400B by 2031) (`17-state-of-the-neoclouds-2026.txt`, `moduledge-neocloud-unit-economics-2026.md`).

### Market Segmentation & Structural Concentration (`17-state-of-the-neoclouds-2026.txt`)
- **399 GPU-Native Operators (74%):** Built specifically to rent GPUs (231 GPU cloud / bare-metal operators, 147 pure neoclouds, 12 serverless inference platforms, 6 compute marketplaces). **53% employ 50 people or fewer** (only 27 employ >500), making key-person risk and backup-operator covenants mandatory for lenders.
- **137 Incumbents Adding GPUs (26%):** Telcos, national HPC AI factories, bitcoin miners, and power developers. **41% employ >500 people**, but for lenders, other business lines mean **competing creditors and cross-collateralized cash flows**.
- **Extreme Capital Concentration:** **10 operators hold 87% of disclosed equity funding** ($16.0B across 63 reporting firms; median raise **$26M**, with 47 of 63 raising under $100M). Geographically, **51% (226 of 439 known)** are U.S.-based, followed by Canada (20), India (19), UK (18), France (12), and Germany (11).
- **Sovereign AI Clouds & National AI Factories (91 operators across 37 countries):** NVIDIA's sovereign AI revenue tripled in FY26 to **>$30B**. Europe hosts 25 of 27 national AI factories (EuroHPC selected 19 AI Factories by March 2026 and opened calls for up to 7 AI Gigafactories); Asia-Pacific hosts 29 of 64 sovereign clouds (South Korea announced >260,000 NVIDIA GPUs; IndiaAI Mission onboarded >38,000 GPUs).

### Bitcoin Miners Pivoting to AI Landlords ($192B in Disclosed Contracts)
After the April 2024 Bitcoin halving crushed hashprice to $49.44/PH/day (and a record low of **$27.74** on June 6, 2026), **34 operators with mining roots** monetized the one asset AI labs could not buy fast: **energized substations and signed utility power** (`17-state-of-the-neoclouds-2026.txt`). Disclosed AI leases total **~$192B across 28 deals**:

| Miner / Landlord | Counterparty | Date | Value | Terms & Structure |
|---|---|---|---|---|
| **Riot Platforms** | Anthropic | Oct 2026 | **$28B** (~$54B w/ ext.) | 15-yr triple-net powered land lease, 910 MW critical IT (Corsicana), $130/kW/mo, 3% escalator |
| **TeraWulf** | Anthropic | Jul 2026 | **$19B** (up to $33B) | 20-yr lease, 401 MW critical IT (Hawesville, KY); **Google rent backstop** signed Nov 2026 |
| **Applied Digital** | CoreWeave | 2025 | **$11B** | Leases covering all 400 MW at Polaris Forge 1 |
| **Core Scientific** | CoreWeave | 2024–2025 | **$10.2B** | 12-yr colocation, ~590 MW HPC infrastructure |
| **Hut 8** | Unnamed IG tenant | May & Jul 2026 | **$19.6B** ($9.8B x 2) | Beacon Point Phases 1 & 2, 15-yr leases totaling 704 MW |
| **IREN** | Microsoft | Nov 2025 | **$9.7B** | 5-yr AI cloud contract, NVIDIA GB300s at Childress |
| **TeraWulf** | Fluidstack (Google backstop) | Oct 2025 | **$9.5B** | Abernathy, TX JV campus, 168 MW critical IT |

---

## 2. Commercial Pricing Tiers: Contract vs. On-Demand vs. Marketplace
Every neocloud earns the spread between realized $/GPU-hour and its all-in ownership cost (depreciation + colocation/power + operations + interest). Published H100 SXM rates in early 2026 (`16-the-neocloud-business-model.txt`, 2,326 pricing observations across 8 providers) span a **4.5x spread**:

| Provider | Model | Early-2026 H100 SXM Rate | Annual Gross / 8-GPU Node (100% Util) | Key Characteristic |
|---|---|---|---|---|
| **CoreWeave** | Multi-year Take-or-Pay | **$6.16/hr** (PCIe held flat at $4.25/hr for 3 yrs) | **$432,000** | Fixed rate card ceiling; $66.8B FY25 backlog (~$104B Jun 2026) |
| **Crusoe** | Energy-backed / Contract | **$3.90/hr** | **$273,312** | Stranded natural gas + Stargate ($11.6B funding May 2025) |
| **Lambda** | Market-priced On-Demand | **$3.44/hr** (swung $2.59 -> $3.49 -> $2.99 -> $3.44) | **$241,000** | 

## Source: `research/deep-surveys/nvidia-backstops-and-circular-financing.md`

# NVIDIA Financing Backstops, Residual Value Insurance, and Circular Credit Risk

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/14`, `22`, `26`; `raw-material/frontier-sources/newmarketpitch-ai-infrastructure-debt-boom-2026.md`).

---

## 1. Dissecting NVIDIA's Five SEC-Filed Financing Mechanisms (October 2026)
A dangerous shorthand in 2026 AI credit markets is assuming that "NVIDIA-backed" means a loan's principal or hardware resale value is guaranteed by a multi-trillion-dollar balance sheet. Primary SEC filings through October 2026 (`22-nvidia-s-financing-backstops.txt`) prove that NVIDIA supports AI infrastructure through **three major signed dollar buckets** across five structures—and **zero signed agreements guarantee used GPU resale prices**:

| Mechanism | Disclosed Scale (SEC Filings, Oct 2026) | Exact Trigger & Who Gets Paid | What It Does NOT Cover |
|---|---|---|---|
| **1. Unsold Capacity Backstops** | **$36 billion** in commitments (typically 6-year terms; e.g., CoreWeave Form 8-K Sept 9, 2025: **$6.3B** order through April 13, 2032) | NVIDIA buys AI cloud capacity the neocloud cannot sell to third parties; neocloud can reclaim capacity to sell at higher rates (sharing revenue with NVIDIA) | Does **not** guarantee loan principal directly or used GPU liquidation value in year 4 |
| **2. AI Cloud Data Center Lease Guarantees** | **$3.5 billion maximum** (NVIDIA Form 10-Q, quarter ended July 26, 2026, Notes 8, 10, 12) | Guarantees select AI clouds' data-center rent obligations to facility landlords | Covers building rent default—zero payout for hardware depreciation |
| **3. PORTS Campus Residual Value Guaranties (SB Energy / OpenAI)** | Capped at **$105 billion** (NVIDIA Form 8-K, Aug 17, 2026, ~4.25 GW Ohio campus leased to OpenAI affiliate) | If OpenAI defaults on campus rent, NVIDIA covers shortfall between guaranteed minimum **lease/power value** and re-lease/sale recovery | Explicitly covers **real-estate lease & power payments**—**does NOT cover GPUs** |
| **4. AI Cloud Agreements** | Embedded in 10-Q commitments | NVIDIA rents cloud compute for its own R&D / enterprise cloud services | Commercial customer revenue, not collateral insurance |
| **5. Vendor Financing Platforms** | Structured credit channels | Facilitates buyer credit access | Not a used-hardware put option |

*Note:* The Financial Times reported on September 29, 2026 that NVIDIA held early talks with insurers regarding resale shortfall cover for neocloud defaults, but no signed GPU resale guarantee existed as of October 2026 (`22-nvidia-s-financing-backstops.txt`). Similarly, **AMD** operates an offtake backstop leveraging its A credit rating (`03-gpu-financing-101.txt`), and **Google** backstopped up to **$1.8B** of Fluidstack's lease obligations to TeraWulf in August 2025 (for 8% warrants) plus TeraWulf's Anthropic Hawesville lease in November 2026 (`08-what-lenders-recover-when-gpu-loans-default.txt`, `17-state-of-the-neoclouds-2026.txt`).

**Advance-Rate Rule:** A pledged NVIDIA capacity backstop can raise a loan's **cash-flow (DSCR) limit** if it matches loan tenor and covers debt service—but it does **nothing** for **collateral liquidation value at default**, which requires independent Residual Value Insurance (`22-nvidia-s-financing-backstops.txt`).

---

## 2. The Four-Layer GPU Cluster Insurance Stack & Hidden Coverage Gaps
Because a colocation facility's property policy covers **only the building shell and never tenant servers**, every financed cluster requires four distinct, non-overlapping protections (`26-insurance-for-gpu-clusters.txt`):

1. **All-Risk Property / EDP / Inland Marine Insurance:**
   - *Terminology precision:* **Inland Marine** is the insurance class; **EDP (Electronic Data Processing)** is the form written for computers; **All-Risk** means *every physical cause of loss is covered unless explicitly excluded* (fire, burst liquid-cooling pipe, sprinkler discharge, power surge, theft)—putting the burden of proof on the insurer.
   - *Surplus Lines & "Crypto Mining" Classification:* Because many carriers still lack an AI-cluster SIC code, policies are frequently placed on **surplus lines** (non-admitted, no state guaranty fund—requiring A.M. Best / Moody's strength checks plus state surplus lines tax, e.g., ~3% in CA) under a *"Crypto Mining Operation"* underwriting class.
   - *Replacement Cost vs. ACV:* Alw

## Source: `research/deep-surveys/spv-debt-stack-and-offtake-underwriting.md`

# SPV Debt Stack, Private Credit vs ABS, and Compute Offtake Underwriting

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/03`, `11`, `12`, `15`, `17`, `18`, `19`; `raw-material/frontier-sources/houlihan-lokey-digital-infra-q1-2026.md`, `peony-neocloud-capital-raise-2026.md`, `newmarketpitch-ai-infrastructure-debt-boom-2026.md`, `quinn-emanuel-ai-datacenter-litigation-2026.md`).

---

## 1. First-Principles Mechanism: Why Bare Metal Cannot Carry Cheap Debt
A single 8-GPU H100 server costs **$200,000–$400,000**, an 8-GPU B200 server runs roughly **$600,000** including networking, and a 576-GPU training cluster costs **$35–$36 million** (`03-gpu-financing-101.txt`, `18-private-credit-and-abs-for-gpus.txt`). Scaling to tens of thousands of GPUs requires billions of dollars—capital that hyperscalers fund from operating cash flow (Microsoft $80B, Amazon $100B, Google $75B AI CapEx in 2025) while independent neoclouds must raise externally.

Why do institutional lenders refuse to lend cheaply against uncontracted GPU hardware?
- **Asymmetric payoff cap:** Equity investors capture 5x–10x upside if spot AI demand surges, whereas debt lenders are capped at their contractual coupon (typically 7%–15% depending on credit quality) while facing 100% downside if spot rates crash (`03-gpu-financing-101.txt`).
- **Two-factor underwriting rule:** Consequently, lenders underwrite GPU debt primarily against **contracted cash flows (Debt Service Coverage Ratio, DSCR)** held inside a bankruptcy-remote **Special Purpose Vehicle (SPV)**—not against projected on-demand or token-inference revenue. As `03-gpu-financing-101.txt` emphasizes, without signed offtake, a new operator must hold ~150% of equipment value in cash/funding and put up 50%–60% equity.

---

## 2. The Capital-Stack Ladder & 2023–2026 Spread Compression
Between 2023 and late 2026, GPU-backed credit matured from bespoke high-yield private credit (SOFR+850 bps) into rated investment-grade delayed-draw term loans (SOFR+225 bps), high-yield senior secured notes, mixed equipment ABS pools, and multi-billion-dollar **UCC § 2A-407 hell-or-high-water finance leases**.

### Verified 2023–2026 Institutional Deal Ledger (SEC Filings & Market Reports)

| Borrower | Date | Amount | Instrument | Pricing / Rating / Key Collateral | Pinned Source |
|---|---|---|---|---|---|
| **CoreWeave** | 2023 | Initial facility | Private credit GPU loan (Blackstone TacOpps) | **SOFR + 850 bps** | `houlihan-lokey-digital-infra-q1-2026.md` |
| **Lambda** | Apr 2024 | $500M | Dedicated GPU SPV (Macquarie) | First-of-its-kind SPV GPU-backed vehicle | `peony-neocloud-capital-raise-2026.md` |
| **CoreWeave** | May 2024 | $7.5B | GPU + customer contract secured debt (Blackstone-led) | **~11% avg variable**; IG + spec-grade tranches; repayments started Jan 2026 | `quinn-emanuel-ai-datacenter-litigation-2026.md` |
| **Galaxy (Helios)** | Aug 2025 | $1.4B | Bank project term loan (Deutsche Bank) | **SOFR (2.50% floor) + 475 bps**; up to 80% LTC; matures Aug 2028 | `17-state-of-the-neoclouds-2026.txt` |
| **TeraWulf** | Oct 2025 | $3.2B | Senior secured notes | **7.75%** due 2030; secured in part by Fluidstack lockbox | `17-state-of-the-neoclouds-2026.txt` |
| **Cipher Mining** | Nov 2025 | $1.4B | Senior secured notes | **7.125%** due 2030 (Barber Lake site) | `17-state-of-the-neoclouds-2026.txt` |
| **Applied Digital** | Nov 2025–Jun 2026 | $6.1B (3 issues) | Senior secured notes | $2.35B @ **9.25%**, $2.15B @ **6.75%**, $1.59B @ **7.00%** | `17-state-of-the-neoclouds-2026.txt` |
| **xAI / Valor** | Jan 2026 | $5.4B | Compute SPV (Apollo) | Dedicated SPV infrastructure transaction | `18-private-credit-and-abs-for-gpus.txt` |
| **Nscale** | Feb 2026 | $1.4B | Delayed-draw term loan (DDTL) | GPU-backed DDTL | `18-private-credit-and-abs-for-gpus.txt` |
| **CoreWeave** | Mar 31, 2026 | Up to $8.5B | First IG-rated GPU DDTL (MUFG-led) | **Moody's A3 / DBRS A (low)**; floating **SOFR + 225 bps**, fixed ~5.9%; matures Mar 2032 | `peony-neocloud-capital-raise-2026.md`, `houlihan-lokey-digital-infra-q1-2026.md` |
| **CoreWeave** | May 18, 2026 | $3.1B | Delayed-draw term loan | **Moody's Ba2**; **SOFR + 450 bps** | `17-state-of-the-neoclouds-2026.txt` |
| **Nebius** | Jul 17, 2026 | $775M | Senior secured GPU facility | **SOFR + 250 bps**; matures Oct 2030; backed by IG customer contract | `17-state-of-the-neoclouds-2026.t
