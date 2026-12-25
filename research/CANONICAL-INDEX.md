# Canonical First-Principles Markdown Library (19 Handcrafted Files — Single Source of Truth)

Every whitepaper, slide deck, investor pitch, and course lecture in this repository pulls from these **19 handcrafted, audited plain-language markdown files**. Each file is verified by `python3 scripts/audit_plain_md.py` for zero jargon, zero clichés, zero analogies, standalone executive headers, and deep first-principles Why-questions.

## Flagship Whitepapers & Field Maps (3)

- **[How AI Computer Loans Actually Work (2023–2026)](../research/whitepaper-gpu-compute-financing-2026.md)** (`fdd59974faf7`)
- **[AI Computer Loans (2026–2031): Five Crowded Startup Slices Around One Open Center](../research/startup-landscape-sota-patents-2026.md)** (`ca7ed06f5df4`)
- **[Six Real Walls, 12 Open Research Problems, and Direct Fixes in AI Computer Loans (2023–2026)](../research/sota-taxonomy-and-research-map.md)** (`3c9ab4b0b4a2`)

## Handcrafted Slide Deck Scripts (3)

- **[How AI Computer Loans Actually Work (2023–2026) — Handcrafted 13-Slide Conference Deck Script](../research/decks/conference-deck-13-slides.md)** (`f340371eac47`)
- **[ComputeCredit OS: One Checked Record for $100M AI Server Loans — Handcrafted 10-Slide Investor & Partner Pitch Script](../research/decks/investor-pitch-10-slides.md)** (`e272953b1181`)
- **[AI Computer Loans (2026–2031): Five Crowded Startup Slices Around One Open Center — Handcrafted 12-Slide Landscape Deck Script](../research/decks/startup-landscape-12-slides.md)** (`c2998f35129f`)

## Handcrafted 6-Lecture First-Principles Course (1)

- **[How AI Computer Loans Actually Work — Handcrafted 6-Lecture First-Principles Course](../research/lectures/course-lectures-first-principles.md)** (`d578e000371a`)

## Deep First-Principles Concept Guides (12)

1. **[Padded Parts Bills (+12.5%) and Fast Chip Generations Decide Whether Year-2 Debt Stays Covered](../research/deep-surveys/bom-hardware-generations-and-oem-selection.md)** — 3 deep Why-sections (`0043bdb089b0`)
2. **[Keeping Power On In Place Recovers $89.5M vs. $45.0M Pull-Out — Why Landlord Access Decides Recovery](../research/deep-surveys/colo-step-in-rights-and-backup-servicers.md)** — 3 deep Why-sections (`0b28c9f544d1`)
3. **[Revocable Room Licenses and 45-Day Power Delays Expose Lenders to $25M+ Losses](../research/deep-surveys/colocation-power-and-deployment-schedule-risk.md)** — 3 deep Why-sections (`97d3a070e678`)
4. **[Thin Rental Price Lists Rewrite 83.1% of Days and Shift 5.71% on Just $480](../research/deep-surveys/compute-price-indices-and-market-risk.md)** — 3 deep Why-sections (`e8163dd0b16d`)
5. **[No Bankruptcy Fast Track: 15-Month Court Freezes Cost −$9.41M While Used Chips Drop in Value](../research/deep-surveys/default-recovery-and-bankruptcy-stay.md)** — 3 deep Why-sections (`6eb42b8f4947`)
6. **[Paying Rack by Rack After Serial Checks Saves $7.54M in Interest and Blocks $241.67M in Stranded Wires](../research/deep-surveys/delayed-draw-term-loans-and-covenants.md)** — 3 deep Why-sections (`f37a5fedf3f0`)
7. **[Why 6-Year Accounting Hides a 2-Year Resale Cliff — Pushing Year-2 Debt to $93.50 per $100](../research/deep-surveys/gpu-depreciation-and-residual-value-risk.md)** — 3 deep Why-sections (`b24822822585`)
8. **[Same Chips, Half the Interest: Why Strong Buyers Cut Loan Rates 7.37 Points (14%+ → 6.36%)](../research/deep-surveys/gpu-loan-spread-compression-and-rated-abs.md)** — 3 deep Why-sections (`606a85c435b2`)
9. **[Lead Banks Hold 72.4% of Votes — Leaving Silent Group Lenders With +$27.75M Extra Loss](../research/deep-surveys/gpu-loan-syndication-and-participations.md)** — 3 deep Why-sections (`16e06a0e7d71`)
10. **[The 69.79% Busy Cliff: Why Fixed Power and Debt Bills Flip Neocloud Cash Negative Fast](../research/deep-surveys/neocloud-unit-economics-and-utilization.md)** — 3 deep Why-sections (`4ab49a3aed6f`)
11. **[$36B in Chip-Maker Capacity Promises Still Leave $0 Signed Guarantee on Used-Chip Resale](../research/deep-surveys/nvidia-backstops-and-circular-financing.md)** — 3 deep Why-sections (`0477d322f93d`)
12. **[Separating One Strong Buyer Into Its Own Box Cuts Loan Rates in Half — Until Power Slips](../research/deep-surveys/spv-debt-stack-and-offtake-underwriting.md)** — 3 deep Why-sections (`e19c6cb5e163`)

## Rebuild & Verify Pipeline
```bash
python3 scripts/audit_plain_md.py
python3 scripts/build_canonical_manifest.py
python3 scripts/audit_html_sync.py
```
