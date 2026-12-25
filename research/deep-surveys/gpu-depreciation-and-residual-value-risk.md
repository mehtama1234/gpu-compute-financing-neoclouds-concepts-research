# Accounting Spreads a Chip's Cost Over 6 Years — While a Faster Chip Cuts Its Resale Value in 2

- **Verified Local Sources:** `raw-material/extracted/05-gpu-residual-value-report-2026.txt`, `raw-material/extracted/18-private-credit-and-abs-for-gpus.txt`, `raw-material/extracted/29-nvidia-gpus-ampere-to-blackwell.txt`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## Start From Scratch (30-Second Plain Picture)
A new AI server can keep turning on and running math for **5 to 6 years**, so accounting books often spread its cost evenly across 6 years. That paper schedule hides a brutal market fact: when a faster chip ships 18 to 24 months later, used resale prices for the older chip drop much faster than the loan balance shrinks. A loan that starts at **$70 borrowed per $100 of new hardware** can climb to **$93.50 owed per $100 of real used resale value** by Year 2 — leaving almost no cushion if the borrower stops paying.

## Why Do Two Clocks Run at Different Speeds on the Same Server?
Three different people look at the exact same 2-year-old server and see three completely different numbers:
1. **The accountant** looks at physical life (**5–6 years**) and spreads the purchase price evenly on paper.
2. **The cloud operator** looks at whether the machine can still earn more hourly rent than its electricity bill.
3. **The lender** looks at what a cash buyer would pay today to take the used rack off its hands after a default. Because newer chips run more AI work per watt of electricity, used resale value drops far faster than physical failure.

## Why Does It Break in the Real World?
- **Historical warning (1979 IBM mainframe crash):** When IBM shipped faster 4300-series mainframes at sharply lower prices, leasing companies holding older 370-series machines suffered massive resale write-downs overnight because paper book values sat far above real cash resale prices.
- **Five ranked threats from the 622,098-unit used-chip dataset:** (1) rapid next-generation chip jumps, (2) sudden drops in AI training demand, (3) oversupply from forced cloud forced sales, (4) losing the server maker's repair plan (**−$3.05M** on a $100M cluster), and (5) export-control rules that shrink the global buyer pool.
- **One counter-force helping Hopper chips:** Tight data-center power and liquid-cooling bottlenecks temporarily propped up air-cooled H100/H200 demand because older rooms could not immediately plug in 120-kilowatt liquid-cooled Blackwell racks.

## Why Is It Hard to Fix? (The Hard Economic Ceiling Wall)
No lender or borrower can stop chip makers from shipping faster silicon every 12 to 24 months. The resale price of an older server has a hard ceiling: nobody will pay more for an old chip than the cost of running the same work on a newer, faster, lower-power chip.

## Direct Fix & What Would Prove This Wrong
- **Direct fix:** Pay down loan principal faster than used resale prices fall (heavy early paydown inside the signed customer contract term), size the loan off verified used resale curves rather than 6-year accounting books, keep transferable maker repair plans active, and pair shorter contracts with real resale-price floor insurance (which launched in 2026 at **20%+** insured floors, replacing fire-only policies that pay **$0** on price drops).
- **What Would Prove This Wrong:** If 3-year-old AI servers consistently resold for 75%+ of original invoice price even after two newer chip generations shipped at lower cost per watt.

## Honest Evidence Boundaries
- The 622,098-unit dataset patterns, 1979 IBM mainframe precedent, Year-2 **$93.50 / $100** debt-to-resale jump, and **$3.05M** repair-plan loss come directly from the pinned local 2026 sources listed above.
- Real-world secondary-market depth for liquid-cooled Blackwell racks remains untested at scale as of late 2026.
