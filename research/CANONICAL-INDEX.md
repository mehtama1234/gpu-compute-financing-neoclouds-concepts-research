# Canonical First-Principles Markdown Library (19 Handcrafted Files — Single Source of Truth)

Every whitepaper, slide deck, investor pitch, and course lecture in this repository pulls from these **19 handcrafted, audited plain-language markdown files**. Each file is verified by `python3 scripts/audit_plain_md.py` for zero jargon, zero clichés, zero analogies, standalone executive headers, and deep first-principles Why-questions.

## Flagship Whitepapers & Field Maps (3)

- **[How AI Computer Loans Actually Work (2023–2026)](../research/whitepaper-gpu-compute-financing-2026.md)** (`2212447b33fd`)
- **[Dozens of Startups Are Solving Pieces of AI Server Lending — Yet Nobody Connects the Whole Loan](../research/startup-landscape-sota-patents-2026.md)** (`9ecbd39e6100`)
- **[Why AI Server Loans Break — And How Lenders, Insurers, and Engineers Fix Each Trap](../research/sota-taxonomy-and-research-map.md)** (`2125120fbb8c`)

## Handcrafted Slide Deck Scripts (3)

- **[How AI Computer Loans Actually Work (2023–2026) — Handcrafted 13-Slide Conference Deck Script](../research/decks/conference-deck-13-slides.md)** (`f340371eac47`)
- **[ComputeCredit OS: One Checked Record for $100M AI Server Loans — Handcrafted 10-Slide Investor & Partner Pitch Script](../research/decks/investor-pitch-10-slides.md)** (`e272953b1181`)
- **[AI Computer Loans (2026–2031): Five Crowded Startup Slices Around One Open Center — Handcrafted 12-Slide Landscape Deck Script](../research/decks/startup-landscape-12-slides.md)** (`c2998f35129f`)

## Handcrafted 6-Lecture First-Principles Course (1)

- **[How AI Computer Loans Actually Work — Handcrafted 6-Lecture First-Principles Course](../research/lectures/course-lectures-first-principles.md)** (`d578e000371a`)

## Deep First-Principles Concept Guides (12)

1. **[Counting Chips Misses a Quarter of the Bill — And Hides Day-1 Markups That Erase Loan Safety](../research/deep-surveys/bom-hardware-generations-and-oem-selection.md)** — 3 deep Why-sections (`15236dd8357f`)
2. **[Unplugged AI Servers Lose Half Their Value Overnight — Keeping Power On Decides Recovery](../research/deep-surveys/colo-step-in-rights-and-backup-servicers.md)** — 3 deep Why-sections (`a0d4d0cfb515`)
3. **[A Data-Center Contract Is a Revocable Permission, Not a Lease — So the Landlord Holds the Power Switch](../research/deep-surveys/colocation-power-and-deployment-schedule-risk.md)** — 3 deep Why-sections (`ba79722d328a`)
4. **[Public GPU Price Lists Can Move on One Small Trade Because Most Real Deals Stay Private](../research/deep-surveys/compute-price-indices-and-market-risk.md)** — 3 deep Why-sections (`f59e1859eb85`)
5. **[Unlike Airplanes, U.S. Bankruptcy Law Has No 60-Day Fast Track to Get AI Servers Back](../research/deep-surveys/default-recovery-and-bankruptcy-stay.md)** — 3 deep Why-sections (`27e5d191e894`)
6. **[Wiring Cash on a Paper Quote Means Paying for Racks Before Anyone Checks a Single Serial Number](../research/deep-surveys/delayed-draw-term-loans-and-covenants.md)** — 3 deep Why-sections (`3e57a92c8884`)
7. **[Accounting Spreads a Chip's Cost Over 6 Years — While a Faster Chip Cuts Its Resale Value in 2](../research/deep-surveys/gpu-depreciation-and-residual-value-risk.md)** — 3 deep Why-sections (`8e27befcf70c`)
8. **[Banks Do Not Lend Against AI Chips — They Lend Against the Customer's Rent Check](../research/deep-surveys/gpu-loan-spread-compression-and-rated-abs.md)** — 3 deep Why-sections (`6846df8b6334`)
9. **[Silent Lenders Put Up the Cash, While the Lead Bank Holds the Vote to Delay Foreclosure](../research/deep-surveys/gpu-loan-syndication-and-participations.md)** — 3 deep Why-sections (`33439a4e9fde`)
10. **[An Empty Server Hour Disappears at Midnight While the Electricity Bill Never Stops](../research/deep-surveys/neocloud-unit-economics-and-utilization.md)** — 3 deep Why-sections (`bd1d5b008a28`)
11. **[A Chip Maker's Capacity Promise Protects Sales Volume — Not the Lender's Loan Principal](../research/deep-surveys/nvidia-backstops-and-circular-financing.md)** — 3 deep Why-sections (`c56ea2729844`)
12. **[Putting One Strong Buyer in a Separate Legal Box Cuts Interest in Half — Until Power Turns On Late](../research/deep-surveys/spv-debt-stack-and-offtake-underwriting.md)** — 3 deep Why-sections (`6727aa507cf7`)

## Rebuild & Verify Pipeline
```bash
python3 scripts/audit_plain_md.py
python3 scripts/build_canonical_manifest.py
python3 scripts/audit_html_sync.py
```
