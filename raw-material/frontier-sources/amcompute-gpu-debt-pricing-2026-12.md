# Primary Source Extract: American Compute — GPU Loan Spreads, Pricing & Rated Financings (Dec 2026)

- **Source URLs:**
  - `https://www.amcompute.com/gpu-debt/pricing` (Updated Dec 1, 2026)
  - `https://www.amcompute.com/offtaker-credit-score`
  - `https://www.amcompute.com/gpu-debt/recent-deals` (Updated Dec 1, 2026)
- **Publisher:** American Compute, Inc.
- **Inspected Date:** 2026-12-08
- **Inspection Scope:** `complete_source_read`

## 1. Observed Pricing Bands (SOFR = 3.98% on Nov 27, 2026, FRBNY)

| Deal Profile | Deals | Observed Range | Median | All-in Median (Nov 27, 2026) |
|---|---:|---|---:|---:|
| GPU loan, IG customer, floating | 5 | SOFR + 2.25–3.00% | SOFR + 2.375% | 6.36% |
| GPU loan, IG customer, fixed | 3 | 5.90–6.78% | 5.96% | 5.96% |
| GPU loan, other customers, floating | 6 | SOFR + 4.00–5.50% | SOFR + 4.75% | 8.73% |
| GPU facility / lease / vendor, fixed, no IG customer | 6 | 9.00–10.00% | 9.505% | 9.50% |
| Onchain GPU loan (USD.AI, $0.2M–$98M) | 17 | 6.50–15.00% | 12.00% | 12.00% |
| Unsecured notes of a GPU cloud (CoreWeave HY) | 5 | 8.50–9.75% | 9.25% | 9.25% |
| AI data center bond, IG-backed (comparison) | 5 | 6.192–7.50% | 6.75% | 6.75% |

## 2. Spread Compression Across CoreWeave & Peer DDTLs (2023–2026)
- CoreWeave DDTL 1.0 (Aug 3, 2023, $2.3B, other customers): SOFR + 9.62% (14.92% all-in on day).
- CoreWeave DDTL 2.0 (May 17, 2024, $7.5B): SOFR + 6.00% (IG contracts) vs. SOFR + 13.00% (other contracts).
- CoreWeave DDTL 3.0 (Jul 31, 2025, $2.6B, OpenAI): SOFR + 4.00%.
- CoreWeave DDTL 4.0 (Mar 31, 2026, $8.5B, Meta take-or-pay): SOFR + 2.25% floating / 5.90% fixed; rated **Moody's A3 / DBRS A (low)** — six notches above CoreWeave's own Ba3 rating.
- CoreWeave DDTL 5.0 (May 18, 2026, $3.1B, other customers): SOFR + 4.50%; Moody's Ba2 / Fitch BB+.
- CoreWeave DDTL 5.5 (Aug 10, 2026, $2.6B, other customers): SOFR + 5.50%; Moody's Ba2 / Fitch BB+.
- IREN Microsoft DDTL (Jun 1, 2026, $1.54B floating / $2.1B fixed): SOFR + 2.25% / 5.96% fixed; Fitch A / DBRS A (low).
- Nscale Ward County DDTL (Aug 31, 2026, $1.85B): SOFR + 2.375%; Moody's Baa1.
- Lambda Term Loan B (Aug 27, 2026, $926M): SOFR + 3.00%; Moody's Baa2.
- Lambda Fixed-Rate DDTL (Oct 1, 2026, $1.01B, insurers/fixed income): 6.78% fixed; DBRS A (low) / Moody's Baa1.

## 3. Offtaker Credit Score & Basel Slotting Advance Rates (`amcompute.com/offtaker-credit-score`)

| Rating Band | Basel Slotting | 1-Year Default Rate | Typical Advance Rate |
|---|---|---|---:|
| BBB- / Baa3 or better | Strong | ~0.15% or less | 75–80% of equipment cost |
| BB+ to BB (Ba1–Ba2) | Good | 0.3–0.6% | 65–75% |
| BB- to B+ (Ba3–B1) | Satisfactory | 0.6–3% | 55–65% |
| B to B- (B2–B3) | Weak | 3–8% | Up to 50% |
| CCC+ / Caa1 or below | Weak | High | Not usually lent against |

- In October 2026 Offtake Tracker data, Anthropic, Microsoft, and Meta accounted for roughly three-quarters of disclosed GPU contract value.
- Stability AI's cloud suppliers forgave ~$100M in 2024 without repossessing hardware.

## 4. Recent Deal Mechanics (Sep–Nov 2026)
- **Core Scientific (Nov 30, 2026, $1.1B DDTL):** $925M drawn at close, $200M conditional; Term SOFR (0% floor) + 3.50% with step-ups from day 90; 364-day tenor.
- **CoreWeave (Nov 30, 2026, $4.3B TL launch):** 6-year secured TL for Meta take-or-pay; price talk SOFR + 3.25%, OID 98.5–99.0.
- **WhiteFiber (Nov 10, 2026, $300M TL/DDTL):** $200M initial + $100M DDTL; Term SOFR (2.00% floor) + 6.00%; 2.50% quarterly amortization.
- **Nebius (Oct 22, 2026, $3.5B bridge):** Term SOFR + 2.75%, stepping up 0.25% every 90 days to 3.50% cap.
- **HIVE / BUZZ HPC (Oct 28, 2026, $129M):** ~80% LTC on $165M GB200 cluster (2,303 GPUs); 9.00% fixed; 3-year full amortization.
