# GPU Depreciation, Useful Life vs Economic Obsolescence, and Residual Value Risk

## Provenance & Pinned Local Sources
- `raw-material/extracted/05-gpu-residual-value-report-2026.txt` (American Compute, GPU Residual Value Report 2026)
- `raw-material/extracted/14-residual-value-insurance-primer.txt` (American Compute, Residual Value Insurance Primer)
- `raw-material/extracted/20-gpus-as-loan-collateral.txt` (American Compute, GPUs as Loan Collateral)
- `raw-material/extracted/21-gpu-depreciation-vs-resale-data.txt` (American Compute, GPU Depreciation vs Resale Data)
- `raw-material/frontier-sources/state-of-ai-gpu-lifetime-2026.md` (State of AI Report Compute Index, Oct 2026)
- `raw-material/frontier-sources/hbs-meta-ai-datacenter-depreciation-2026.md` (Harvard Business School Case on Meta AI Data Center Depreciation, 2026)
- `raw-material/frontier-sources/moduledge-neocloud-unit-economics-2026.md` (ModulEdge, How the GPU Cloud Business Works, 2026)
- `raw-material/frontier-sources/quinn-emanuel-ai-datacenter-litigation-2026.md` (Quinn Emanuel Client Alert, Mar 2026)

---

## 1. First-Principles Mechanism: Physical Life vs Economic Life
A data-center building shell can operate for 20–30 years, and an NVIDIA GPU's silicon can physically power on and execute matrix multiplications for 5–6+ years. Yet **economic useful life** ends the day a newer GPU generation delivers the same tokens-per-second using so much less electricity and rack space that the older chip can no longer earn more than its hosting, power, and maintenance costs.

This creates a hard **boundary constraint** between two clocks:
1. **The Silicon / Accounting Clock:** Major operators and hyperscalers have extended accounting depreciation schedules to 4–6 years (`16-the-neocloud-business-model.txt`, `hbs-meta-ai-datacenter-depreciation-2026.md`):
   - CoreWeave: **6 years** straight-line (`state-of-ai-gpu-lifetime-2026.md`)
   - Meta Platforms: extended from **4 years to 5.5 years**, reducing 2025 depreciation expense by **$2.9 billion** (`hbs-meta-ai-datacenter-depreciation-2026.md`)
   - Lambda: **5 years**; Nebius: **4 years** (`16-the-neocloud-business-model.txt`)
2. **The Market / Obsolescence Clock:** Every 18–24 months, a new architecture (Ampere -> Hopper -> Blackwell) shifts frontier training demand upward and compresses rental pricing on prior-generation hardware.

## 2. Empirical Price Compression & Residual Bands
Verified market data across our pinned sources quantifies how sharply rental yields and resale bands move:
- **Rental Compression:** H100 rentals peaked above **$8.00/hour** in 2023 and fell to **$2.85–$3.50/hour** by early 2026—a **64–75% decline** (`moduledge-neocloud-unit-economics-2026.md`).
- **Wide Year-3 Residual Spread:** A fleet of H100 servers worth **$10M** at purchase can plausibly resell for anywhere between **$3M and $7M** after three years depending on NVIDIA's product cadence, AI demand, export controls, and AMD/custom-ASIC competition (`14-residual-value-insurance-primer.txt`).
- **TCO Sensitivity to Residual Value:** On a 256-GPU B200 cluster ($20M hardware, 3-year horizon), assuming 15% year-3 residual value ($2.957M) yields a $28.0M 3-year TCO; dropping residual value to 0% pushes TCO up by $3.0M to $31.0M (`27-owning-vs-renting-gpu-clusters.txt`).
- **Repayment Collision:** `quinn-emanuel-ai-datacenter-litigation-2026.md` notes that principal repayments on 2024 GPU-collateralized facilities began in January 2026 just as secondary-market collateral values were declining steeply.

## 3. Why Accounting Depreciation Distorts Credit Safety
Extending server depreciation from 3 years to 5–6 years immediately boosts reported GAAP operating income (as shown by Meta's $2.9B depreciation reduction). However, for a **debt lender**, accounting schedules do not change cash liquidation value. If a 5-year loan amortizes linearly while the collateral's resale value decays exponentially (e.g., losing 55–70% of value by year 3), the loan's **Loan-to-Value (LTV)** ratio rises above 100% mid-life—leaving the lender structurally undercollateralized precisely when the borrower faces re-leasing risk.

## 4. Fundamental Limit
**`boundary_constraint`**: The physical energy-per-flop and memory-bandwidth frontier advances on a 18–24 month semiconductor cadence; once newer chips lower unit compute cost below an older chip's marginal power + colocation + debt-service floor, no accounting schedule can preserve the older hardware's economic collateral value.
