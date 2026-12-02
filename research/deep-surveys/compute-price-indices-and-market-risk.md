# Compute Price Indices, Re-Leasing Risk, and Thin-Market Settlement

## Provenance & Pinned Local Sources
- `raw-material/extracted/04-kbra-on-gpu-re-leasing-risk.txt` (KBRA: AI Compute Financings — Evaluating Re-Leasing Risk for GPUs and TPUs)
- `raw-material/extracted/05-gpu-residual-value-report-2026.txt` (American Compute, GPU Residual Value Report 2026)
- `raw-material/extracted/13-gpu-finance-glossary.txt` (American Compute, GPU Finance Glossary)
- `raw-material/frontier-sources/arxiv-2611-20242-markets-for-compute-and-inference.md` (arXiv:2611.20242, Markets for Compute and Inference: Structure, Financing, and Risk, Nov 15, 2026)

---

## 1. First-Principles Mechanism: Why Re-Leasing Risk Needs a Trustworthy Price Signal
When an initial 3-year hyperscaler offtake contract expires—or terminates early—the SPV or lender faces **re-leasing risk** (`04-kbra-on-gpu-re-leasing-risk.txt`): the cluster must be re-contracted to new customers at prevailing market rates for aging silicon, often after a downtime gap.

To price re-leasing haircuts, enforce dynamic Loan-to-Value (LTV) covenants, or settle compute-price hedges, lenders need a transparent, manipulation-resistant benchmark index of GPU rental rates.

## 2. Empirical Audit of Live Compute Indices (arXiv:2611.20242, Nov 2026)
The November 2026 academic study *Markets for Compute and Inference: Structure, Financing, and Risk* (`arxiv-2611-20242-markets-for-compute-and-inference.md`) audited the three major live GPU rental indices and uncovered severe structural information limits:

| Index | Data Source | Verified Structural Weakness (arXiv:2611.20242) |
|---|---|---|
| **Silicon Data** | Normalized daily rental offers (on-demand, interruptible, reserved) | Normalization described only in words; proprietary subscription data. |
| **Ornn** | Volume-weighted trimmed mean of running rental transactions (1-hr windows) | **Retroactive revisions:** Between captures on Sept 23 and Nov 10, 2026, **143 of 172 overlapping daily values changed** by up to **5.6%**. |
| **GPU Rental Prices** | Free chain-linked posted rate-card index | **Formula restatement:** On Oct 26, 2026, restated entire history after arithmetic-mean drift caused upward bias—dropping that day's print from **122.96** to **109.72** (-10.8%). |

## 3. Two Opposite Manipulation Vectors
As `arxiv-2611-20242-markets-for-compute-and-inference.md` proves, the two index constructions fail in opposite ways:
1. **Posted-Price (Rate-Card) Indices:** Can be moved at **near-zero cost without executing a single trade**, simply by editing posted prices on capacity a provider barely sells. Requires strict volume weighting and staleness filters.
2. **Transaction-Based Indices:** Require real trades to move, but in a **thin spot market**, the cost of a small loss-making trade to push the settlement print can be tiny compared to the payout on a large derivative or loan covenant tied to that index. Requires minimum volume thresholds, per-participant share caps, and multi-day settlement windows.

## 4. Fundamental Limit
**`information`**: Because GPU rental markets remain fragmented, opaque, and thin, published price indices suffer from retroactive restatements, rate-card noise, and thin-market manipulation—preventing lenders from reliably marking collateral to market or settling financial hedges without explicit revision and volume-guard rules.
