# gpu-compute-financing-neoclouds-concepts-research — Why can one company borrow cheaply inside a box while its main bonds pay high rates?

# separate company box Debt Stack, Private Credit vs ABS, and Compute Offtake Underwriting

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/03`, `11`, `12`, `15`, `17`, `18`, `19`; `raw-material/frontier-sources/houlihan-lokey-digital-infra-q1-2026.md`, `peony-neocloud-capital-raise-2026.md`, `newmarketpitch-ai-infrastructure-debt-boom-2026.md`, `quinn-emanuel-ai-datacenter-litigation-2026.md`).

---

## 1. First-Principles Mechanism: Why Bare Metal Cannot Carry Cheap Debt
A single 8-GPU H100 server costs **$200,000–$400,000**, an 8-GPU B200 server runs roughly **$600,000** including networking, and a 576-GPU training cluster costs **$35–$36 million** (`03-gpu-financing-101.txt`, `18-private-credit-and-abs-for-gpus.txt`). Scaling to tens of thousands of GPUs requires billions of dollars—capital that hyperscalers fund from operating cash flow (Microsoft $80B, Amazon $100B, Google $75B AI CapEx in 2025) while independent neoclouds must raise externally.

Why do institutional lenders refuse to lend cheaply against uncontracted GPU hardware?
- **Asymmetric payoff cap:** Equity investors capture 5x–10x upside if spot AI demand surges, whereas debt lenders are capped at their contractual coupon (typically 7%–15% depending on credit quality) while facing 100% downside if spot rates crash (`03-gpu-financing-101.txt`).
- **Two-factor checking and pricing rule:** Consequently, lenders check and price GPU debt primarily against **contracted cash flows (Debt Service Coverage Ratio, cash coming in vs. debt due)** held inside a bankruptcy-remote **Special Purpose Vehicle (separate company box)**—not against projected on-demand or token-inference revenue. As `03-gpu-financing-101.txt` emphasizes, without signed offtake, a new operator must hold ~150% of equipment value in cash/funding and put up 50%–60% equity.

---

## 2. The Capital-Stack Ladder & 2023–2026 Spread Compression
Between 2023 and late 2026, GPU-backed credit matured from bespoke high-yield private credit (SOFR+850 basis points (0.01%)) into rated investment-grade delayed-draw term loans (SOFR+2.25 percentage points), high-yield senior secured notes, mixed equipment ABS pools, and multi-billion-dollar **UCC § 2A-407 hell-or-high-water finance leases**.

### Verified 2023–2026 Institutional Deal Ledger (SEC Filings & Market Reports)

| Borrower | Date | Amount | Instrument | Pricing / Rating / Key Financed servers | Pinned Source |
|---|---|---|---|---|---|
| **CoreWeave** | 2023 | Initial facility | Private credit GPU loan (Blackstone TacOpps) | **SOFR + 850 basis points (0.01%)** | `houlihan-lokey-digital-infra-q1-2026.md` |
| **Lambda** | Apr 2024 | $500M | Dedicated GPU separate company box (Macquarie) | First-of-its-kind separate company box GPU-backed vehicle | `peony-neocloud-capital-raise-2026.md` |
| **CoreWeave** | May 2024 | $7.5B | GPU + customer contract secured debt (Blackstone-led) | **~11% avg variable**; IG + spec-grade slices; repayments started Jan 2026 | `quinn-emanuel-ai-datacenter-litigation-2026.md` |
| **Galaxy (Helios)** | Aug 2025 | $1.4B | Bank project term loan (Deutsche Bank) | **SOFR (2.50% floor) + 475 basis points (0.01%)**; up to 80% LTC; matures Aug 2028 | `17-state-of-the-neoclouds-2026.txt` |
| **TeraWulf** | Oct 2025 | $3.2B | Senior secured notes | **7.75%** due 2030; secured in part by Fluidstack lockbox | `17-state-of-the-neoclouds-2026.txt` |
| **Cipher Mining** | Nov 2025 | $1.4B | Senior secured notes | **7.125%** due 2030 (Barber Lake site) | `17-state-of-the-neoclouds-2026.txt` |
| **Applied Digital** | Nov 2025–Jun 2026 | $6.1B (3 issues) | Senior secured notes | $2.35B @ **9.25%**, $2.15B @ **6.75%**, $1.59B @ **7.00%** | `17-state-of-the-neoclouds-2026.txt` |
| **xAI / Valor** | Jan 2026 | $5.4B | Compute separate company box (Apollo) | Dedicated separate company box infrastructure transaction | `18-private-credit-and-abs-for-gpus.txt` |
| **Nscale** | Feb 2026 | $1.4B | Delayed-draw term loan (staged draw loan) | GPU-backed staged draw loan | `18-private-credit-and-abs-for-gpus.txt` |
| **CoreWeave** | Mar 31, 2026 | Up to $8.5B | First IG-rated GPU staged draw loan (MUFG-led) | **Moody's A3 / DBRS A (low)**; floating **SOFR + 2.25 percentage points**, fixed ~5.9%; matures Mar 2032 | `peony-neocloud-capital-raise-2026.md`, `houlihan-lokey-digital-infra-q1-2026.md` |
| **CoreWeave** | May 18, 2026 | $3.1B | Delayed-draw term loan | **Moody's Ba2**; **SOFR + 450 basis points (0.01%)** | `17-state-of-the-neoclouds-2026.txt` |
| **Nebius** | Jul 17, 2026 | $775M | Senior secured GPU facility | **SOFR + 250 basis points (0.01%)**; matures Oct 2030; backed by IG customer contract | `17-state-of-the-neoclouds-2026.txt` |
| **Lambda** | May–Oct 2026 | $1.0B | Syndicated / fixed-rate senior secured | **Moody's Baa1**; **6.78% fixed** backed by two IG customers | `17-state-of-the-neoclouds-2026.txt` |
| **Stonebriar / Wingspire** | Oct 2026 | $869M / $407M+ | Mixed equipment ABS pools | GPUs comprise **~15%** (Stonebriar) and **~20%** (Wingspire) of financed servers | `17-state-of-the-neoclouds-2026.txt` |
| **Saturn Funding Trust (SpaceX)** | Nov 16, 2026 | $29.6B rated ($27.2B sr / $2.4B sub) | 5-yr triple-net **hell-or-high-water** finance lease (Vera Rubin NVL72) | Preliminary **KBRA A-**; largest slice reported at **8.259%** (~332 basis points (0.01%) over 7-yr UST) | KBRA / Reuters (Nov 2026) |

### The "Missing Middle" in GPU Debt Markets
While the top 10 operators hold **87% of disclosed equity funding** and access rated A3/Baa1 term loans, **174 mid-sized GPU-native operators** (11–200 employees, $10M–$99M equity raised) sit in a financing gap (`17-state-of-the-neoclouds-2026.txt`): too small for rated public group lending, yet too large for simple bilateral bank lines. They rely on four lender categories (`03-gpu-financing-101.txt`):
1. **Boutique tech-focused private credit funds** (since giants like Apollo/Blue Owl focus on $500M+ checks).
2. **Infrastructure funds** (e.g., Macquarie, DigitalBridge).
3. **Crypto-native yield capital / DePIN credit pools** (e.g., USD.AI).
4. **IT Equipment Finance Lessors** (e.g., Data Sales, NFS Capital) offering **FMV operating leases** (~20% down payment vs ~30%–50% equity for loans, lower monthly payments, and end-of-term return/extend/buyout options capped around ~50% OEC or 12-month extensions at ~30%–40% of original monthly rent).

---

## 3. Anatomy of a Compute Offtake Agreement (MSA + Order Form)
Every institutional compute offtake deal splits into two legal layers (`11-compute-offtake-agreement.txt`):
- **Master Services Agreement (MSA)** (sometimes titled *Partner Statement of Work* in IREN/Microsoft or *Commercial Agreement* in Nebius/Meta): Negotiated once, no fixed end date, sets legal guardrails (liability caps, SLA structure, indemnification, termination, affiliate ordering rights so global subsidiaries can sign under the same framework).
- **Order Form:** Negotiated per cluster, defines the cash-flow engine (exact GPU SKU and count, interconnect, hourly/monthly price, fixed term, payment schedule, upfront deposits, and delivery dates).

### Major SEC-Filed Compute Offtake Contracts

| Provider / Customer | Contract Value | Term | Notable Structural Terms (SEC Filings) |
|---|---|---|---|
| **CoreWeave / OpenAI** | **$11.9B** | 5 years | Bare-metal MSA (Exhibit 10.24); CoreWeave issues **$350M in IPO stock** to OpenAI; Section 10(c) grants OpenAI right to force assignment to a substitute operator within **2 business days** upon CoreWeave insolvency. |
| **CoreWeave / Microsoft** | **$10.0B** | 7 years (2023–2030) | At least 5 Order Forms; **62% of CoreWeave 2024 rev** and **67% of 2025 rev**; includes **120-day stale-invoice waiver** and hardware-specific SLA payment suspension on broken nodes. |
| **IREN / Microsoft** | **$9.7B** | 5 years (to 2031) | Partner SOW (Form 8-K); NVIDIA GB300s at Childress; requires **20% upfront prepayment per slice**, credited against fees due **after month 24**. |
| **Nebius / Meta** | **$2.9B** | 5 years | Commercial Agreement (Form 6-K, 2025). |
| **SharonAI / ESDS** | **$1.25B** | 5 years | 8,200 NVIDIA B300s in Australia (Form 10-Q Ex 10.17); requires **$140M in letters of credit / bank guarantees** + monthly advance billing; prohibits termination for convenience during first **36 months**. |
| **HPE / Soluna** | **$34.3M** | 36 months | SEC Exhibit 10.105 (2024); required **$10,293,350 (30%) upfront deposit** before effective date; **6 consecutive months** of SLA breach triggers Material Adverse Change (MAC) termination + refund. |

### The Three Commercial Commitment Models (`11-compute-offtake-agreement.txt`)
1. **Reserved Instances (Take-or-Pay):** Exclusive named hardware, locked rate, fixed monthly advance payment whether used or not, typically 30–60 day pre-start deposit. High lender visibility (Bit Digital 10-K cites **$2.15–$3.40/card-hr** across 36-month H200/Blackwell deals).
2. **Bulk Credits:** Prepaid non-refundable dollar pool drawn down at prevailing rates; committed spend, but uncertain monthly drawdown timing.
3. **On-Demand:** Requires MSA execution for enterprise procurement, billed monthly in arrears at variable posted rates; **not bankable** for traditional GPU debt.

---

## 4. The Clauses Lenders Read First (Cash-Flow Protection & Traps)
A lender's checking and pricing team audits six exact clauses before issuing a term sheet (`11-compute-offtake-agreement.txt`, `03-gpu-financing-101.txt`):
1. **No-Offset Clause:** Customer must pay invoices on schedule even during a billing or SLA dispute; disputes settle separately via later refund. Without no-offset, a customer can starve separate company box debt service over a minor technical disagreement.
2. **UCC § 2A-407 Hell-or-High-Water vs. Hardware-Specific SLAs:** Under a hell-or-high-water finance lease (e.g., SpaceX/Saturn Funding Trust), once equipment is accepted, rent is *"irrevocable and independent"* and cannot be excused even if chips break or become obsolete. By contrast, a **hardware-specific SLA** (e.g., CoreWeave/Microsoft) stops billing on broken nodes after consecutive failed days, whereas a **credit SLA** keeps cash flowing and only issues future-purchase credits (claimed within 30–60 days).
3. **SLA Material Adverse Change (MAC):** Sustained SLA breach (e.g., 6 consecutive months in HPE/Soluna) lets the customer terminate and demand a refund—an instant loan default trigger.
4. **Asymmetric Termination Remedies:** On customer breach (after a 30–45 day cure period), the provider accelerates **100% of remaining contract fees** (offset by re-leasing proceeds). On provider breach (including missed deployment deadlines), the provider refunds only unused prepaid fees—leaving the lender holding idle hardware.
5. **Three-Tier Liability Caps:** Standard on a $10M/month contract: **General cap = 6 months of fees ($60M)**; **Security/data breach cap = 12 months ($120M)**; **Uncapped** for willful misconduct, gross negligence, IP indemnification, and confidentiality. Consequential damages are waived, *except* government fines, breach notification, and 1-year credit monitoring often count as direct damages inside the cap.
6. **Three Force Majeure Regimes:** Lenders insist on *"payments delayed but not excused"* rather than *"30-day termination + prepaid refund"* or *"exempt from payment during outage"* (which exposes debt service during export bans or grid failures).

---

## 5. resale-price insurance-Backed Short-Offtake Loans & The 9-Step Financing Playbook
Because most emerging neocloud customers refuse 3-year take-or-pay commitments, **resale-price insurance-based loans** (`03-gpu-financing-101.txt`) bridge the gap:
- **Months 1–9:** Covered by a 9-month take-or-pay offtake contract (which commands higher $/GPU-hr than 3-year deals).
- **Months 10–18:** Backed by A- rated Residual Value Insurance covering resale value if the operator stops paying, letting the operator pivot to higher-margin on-demand or token inference from month 10 onward.
- **Standard Term Sheet Parameters:** 50%–80% loan share of hardware value (new operators bring ~50% equity + 6 months OpEx cash reserve; emerging operators 30%–40% equity), 2–3 year traditional term (18 months with resale-price insurance), 7%–10% interest with an S&P investment-grade customer vs ~15% for smaller/unrated deals, and **Compute Default Protection** (surety/contractual liability cover paying up to 12 months of missed payments during a qualifying offtaker interruption).

---

## 6. Structural Subordination & The Incentive / Proxy Gap
Why did CoreWeave simultaneously price an **$8.5B Moody's A3 separate company box at SOFR + 2.25 percentage points** (March 2026) while tracked unsecured parent-level CoreWeave bonds traded at a **14.04% median yield** (~9.3 percentage points over Treasuries, October 29, 2026; `newmarketpitch-ai-infrastructure-debt-boom-2026.md`) despite a **$104B revenue backlog**?
- **Structural Subordination:** Separate company boxes pledge the crown-jewel hyperscaler receivables and first-lien hardware exclusively to senior separate company box lenders. Parent-level creditors absorb everything left outside the fence: construction delays, uncontracted capacity, buyer concentration (Microsoft at 67% of 2025 revenue), and refinancing risk.
- **Fundamental Limit (`incentive_or_proxy_gap`):** Senior separate company boxes and take-or-pay contracts serve as legal proxies for riskless cash flow, yet borrowers retain asymmetric incentives to accept tight delivery cutoffs, thin parent equity cushions, and concentrated buyers—leaving parent creditors and junior slices exposed the moment execution slips.

---

# Why can one company borrow cheaply inside a box while its main bonds pay high rates?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** fence, promise, buyer, rate, deadline

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why does a lender charge a low interest rate on one fenced-off loan while charging a steep rate to the exact same parent company?

A lender charges a low rate only when a strong buyer signs a firm promise to pay inside a legal fence. That fence keeps the buyer payments away from the parent company's other bills. The answer changes if the builder misses a delivery deadline and the buyer cancels the promise.

## 5-Rung Why-Ladder (Fundamental Limit: `incentive_or_proxy_gap`)
1. **What changed:** Lenders moved from general corporate loans backed by bare computing hardware to ring-fenced Special Purpose Vehicles (SPVs) backed by multi-year take-or-pay compute offtake contracts from investment-grade buyers.
2. **Why it helps:** Separating the contracted buyer payments into a legally isolated entity prevents other creditors from claiming those cash flows and ties debt repayment directly to a creditworthy customer's signed payment schedule.
3. **Why that matters:** It narrows the incentive and proxy gap between a fast-growing operator and cautious credit investors, dropping senior spreads from SOFR+850 bps in 2023 to SOFR+225 bps in March 2026 while isolating risk away from parent-level debt.
4. **Simple picture:** Imagine a small delivery firm that puts one new truck and a signed three-year contract from a giant grocery chain inside a locked box so the bank gets paid straight from the grocery checks before anyone else touches the cash.
5. **What would disprove it:** Compare borrowing spreads on GPU-backed SPVs with investment-grade take-or-pay contracts against uncontracted bare-metal loans from the same borrower; if spreads do not compress or if parent bond yields fall to match SPV spreads without new collateral, the ring-fencing mechanism is falsified.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A builder finances a single apartment building with a non-recourse mortgage backed by a five-year government master lease, paying far less interest than on its general corporate credit line.
- **Where the analogy breaks:** An apartment building keeps its value for decades if the tenant leaves, whereas AI server hardware loses commercial value rapidly if a delivery delay lets the offtaker walk away.
- **Boundary / counterexample:** Ring-fencing protects senior SPV lenders only if the buyer is creditworthy, delivery milestones are met inside cure windows, and customer concentration does not trigger a correlated renegotiation.
- **Transfer puzzle:** A regional airline buys ten new cargo jets inside a separate subsidiary backed by a five-year fixed-payment contract from a major parcel carrier, while its parent airline still pays 13% on unsecured notes. Halfway through setup, a parts shortage delays jet certification past the parcel carrier's 60-day cancellation cutoff. *What happens to the cheap subsidiary loan once the cancellation cutoff passes, and which single contract guard would have prevented the collapse?*
  - *Strong answer:* Predicts that the parcel carrier can cancel its payment promise, stripping away the cash-flow shield and turning the low-rate subsidiary loan into an exposed aircraft-collateral bet; identifies an extended cure window or milestone buffer aligned to certification lead times as the missing guard.
  - *Common misconception:* Assumes the lender is still completely safe because the ten new cargo jets are physically brand new and held inside a separate legal box.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Special Purpose Vehicle (SPV)** (the separate legal fence holding one cluster's machines and customer receivables), **Compute Offtake Agreement (MSA + Order Form)** (the customer's binding multi-year payment promise split into legal rules and payment schedules), **Structural Subordination** (leaving parent-level bondholders behind fenced-off senior lenders in the repayment line)
- **Source:** `research/deep-surveys/spv-debt-stack-and-offtake-underwriting.md` (SHA-256: `0fc0bff38fea63ff…`)
- **What proof does not establish:** Observed spread compression from SOFR+850 to SOFR+225 reflects 2023-2026 hyperscaler demand and does not prove SPV structures will hold investment-grade ratings through a broad AI capex downturn.
