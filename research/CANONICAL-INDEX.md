# Canonical First-Principles Markdown Library (19 Handcrafted Files — Single Source of Truth)

Every whitepaper, slide deck, investor pitch, and course lecture in this repository pulls from these **19 handcrafted, audited plain-language markdown files**. Each file is verified by `python3 scripts/audit_plain_md.py` for zero jargon, zero clichés, zero analogies, standalone executive headers, and deep first-principles Why-questions.

## Flagship Whitepapers & Field Maps (3)

- **[How AI Computer Loans Actually Work (2023–2026)](../research/whitepaper-gpu-compute-financing-2026.md)** (`da701b88925a`)
- **[Dozens of Startups Are Solving Pieces of AI Server Lending — Yet Nobody Connects the Whole Loan](../research/startup-landscape-sota-patents-2026.md)** (`d6c044ede99e`)
- **[Why AI Server Loans Break — And How Lenders, Insurers, and Engineers Fix Each Trap](../research/sota-taxonomy-and-research-map.md)** (`c7982bbb1983`)
- **[Why One Modular Whole-Cent System Stops a Day-1 Paper Mistake From Becoming a Year-2 Cash Loss](../research/platform-system-design-and-modular-blocks.md)** (`6587d0f5405f`)
- **[Where AI Computer Financing Is Headed (2026–2031): Five Structural Shifts Reshaping Hardware Credit](../research/keynote-field-trends-and-subtrends-2026-2031.md)** (`7d3a372dec8d`)

## Handcrafted Slide Deck Scripts (3)

- **[How AI Computer Loans Actually Work (2023–2026) — Handcrafted 13-Slide Conference Deck Script](../research/decks/conference-deck-13-slides.md)** (`eee31426858a`)
- **[ComputeCredit OS: One Checked Record for $100M AI Server Loans — Handcrafted 10-Slide Investor & Partner Pitch Script](../research/decks/investor-pitch-10-slides.md)** (`65a121d98bdc`)
- **[AI Computer Loans (2026–2031): Five Crowded Startup Slices Around One Open Center — Handcrafted 12-Slide Landscape Deck Script](../research/decks/startup-landscape-12-slides.md)** (`c650809bb4f7`)

## Handcrafted 6-Lecture First-Principles Course (1)

- **[How AI Computer Loans Actually Work — Handcrafted 6-Lecture Ground-Zero Course](../research/lectures/course-lectures-first-principles.md)** (`8b198c2e651e`)

## Deep First-Principles Concept Guides (12)

1. **[Counting Chips Misses a Quarter of the Bill — And Hides Day-1 Markups That Erase Loan Safety](../research/deep-surveys/bom-hardware-generations-and-oem-selection.md)** — 3 deep Why-sections (`cf0eca1e8c51`)
2. **[Unplugged AI Servers Lose Half Their Value Overnight — Keeping Power On Decides Recovery](../research/deep-surveys/colo-step-in-rights-and-backup-servicers.md)** — 3 deep Why-sections (`e4883fe99638`)
3. **[A Data-Center Contract Is a Revocable Permission, Not a Lease — So the Landlord Holds the Power Switch](../research/deep-surveys/colocation-power-and-deployment-schedule-risk.md)** — 3 deep Why-sections (`80d62cace3ce`)
4. **[Public GPU Price Lists Can Move on One Small Trade Because Most Real Deals Stay Private](../research/deep-surveys/compute-price-indices-and-market-risk.md)** — 3 deep Why-sections (`70dc53ca5d12`)
5. **[Unlike Airplanes, U.S. Bankruptcy Law Has No 60-Day Fast Track to Get AI Servers Back](../research/deep-surveys/default-recovery-and-bankruptcy-stay.md)** — 3 deep Why-sections (`714498517157`)
6. **[Wiring Cash on a Paper Quote Means Paying for Racks Before Anyone Checks a Single Serial Number](../research/deep-surveys/delayed-draw-term-loans-and-covenants.md)** — 3 deep Why-sections (`ab7123d67927`)
7. **[Accounting Spreads a Chip's Cost Over 6 Years — While a Faster Chip Cuts Its Resale Value in 2](../research/deep-surveys/gpu-depreciation-and-residual-value-risk.md)** — 3 deep Why-sections (`70e8a7eceb41`)
8. **[Banks Do Not Lend Against AI Chips — They Lend Against the Customer's Rent Check](../research/deep-surveys/gpu-loan-spread-compression-and-rated-abs.md)** — 3 deep Why-sections (`d6e27bff4578`)
9. **[Silent Lenders Put Up the Cash, While the Lead Bank Holds the Vote to Delay Taking Back Servers](../research/deep-surveys/gpu-loan-syndication-and-participations.md)** — 3 deep Why-sections (`18489c8cc189`)
10. **[An Empty Server Hour Disappears at Midnight While the Electricity Bill Never Stops](../research/deep-surveys/neocloud-unit-economics-and-utilization.md)** — 3 deep Why-sections (`bd1d5b008a28`)
11. **[A Chip Maker's Capacity Promise Protects Sales Volume — Not the Lender's Loan Balance](../research/deep-surveys/nvidia-backstops-and-circular-financing.md)** — 3 deep Why-sections (`374242797e25`)
12. **[Putting One Strong Buyer in a Separate Legal Box Cuts Interest in Half — Until Power Turns On Late](../research/deep-surveys/spv-debt-stack-and-offtake-underwriting.md)** — 3 deep Why-sections (`3dc9066f685d`)

## Rebuild & Verify Pipeline
```bash
python3 scripts/audit_plain_md.py
python3 scripts/build_canonical_manifest.py
python3 scripts/audit_html_sync.py
```
