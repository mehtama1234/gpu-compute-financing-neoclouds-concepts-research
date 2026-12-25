# $36B in Chip-Maker Capacity Promises Still Leave $0 Signed Guarantee on Used-Chip Resale

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/14`, `22`, `26`; `raw-material/frontier-sources/newmarketpitch-ai-infrastructure-debt-boom-2026.md`).
> **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

**Why do \$36B in chip-maker capacity backstops still leave lenders with \$0 in signed protection on used-GPU resale prices?** Because SEC filings show those commitments buy unsold cloud hours or back building leases—they do not guarantee loan principal or the liquidation value of hardware in Year 4.

---

## 1. Dissecting NVIDIA's Five SEC-Filed Financing Mechanisms (October 2026)
A dangerous shorthand in 2026 AI credit markets is assuming that "NVIDIA-backed" means a loan's principal or hardware resale value is guaranteed by a multi-trillion-dollar balance sheet. Primary SEC filings through October 2026 (`22-nvidia-s-financing-backstops.txt`) prove that NVIDIA supports AI infrastructure through **three major signed dollar buckets** across five structures—and **zero signed agreements guarantee used GPU resale prices**:

| Mechanism | Disclosed Scale (SEC Filings, Oct 2026) | Exact Trigger & Who Gets Paid | What It Does NOT Cover |
|---|---|---|---|
| **1. Unsold Capacity Backstops** | **$36 billion** in commitments (typically 6-year terms; e.g., CoreWeave Form 8-K Sept 9, 2025: **$6.3B** order through April 13, 2032) | NVIDIA buys AI cloud capacity the neocloud cannot sell to third parties; neocloud can reclaim capacity to sell at higher rates (sharing revenue with NVIDIA) | Does **not** guarantee loan principal directly or used GPU liquidation value in year 4 |
| **2. AI Cloud Data Center Lease Guarantees** | **$3.5 billion maximum** (NVIDIA Form 10-Q, quarter ended July 26, 2026, Notes 8, 10, 12) | Guarantees select AI clouds' data-center rent obligations to facility landlords | Covers building rent default—zero payout for hardware depreciation |
| **3. PORTS Campus Residual Value Guaranties (SB Energy / OpenAI)** | Capped at **$105 billion** (NVIDIA Form 8-K, Aug 17, 2026, ~4.25 GW Ohio campus leased to OpenAI affiliate) | If OpenAI defaults on campus rent, NVIDIA covers shortfall between guaranteed minimum **lease/power value** and re-lease/sale recovery | Explicitly covers **real-estate lease & power payments**—**does NOT cover GPUs** |
| **4. AI Cloud Agreements** | Embedded in 10-Q commitments | NVIDIA rents cloud compute for its own R&D / enterprise cloud services | Commercial customer revenue, not financed servers insurance |
| **5. Vendor Financing Platforms** | Structured credit channels | Facilitates buyer credit access | Not a used-hardware put option |

*Note:* The Financial Times reported on September 29, 2026 that NVIDIA held early talks with insurers regarding resale shortfall cover for neocloud defaults, but no signed GPU resale guarantee existed as of October 2026 (`22-nvidia-s-financing-backstops.txt`). Similarly, **AMD** operates an offtake backstop leveraging its A credit rating (`03-gpu-financing-101.txt`), and **Google** backstopped up to **$1.8B** of Fluidstack's lease obligations to TeraWulf in August 2025 (for 8% warrants) plus TeraWulf's Anthropic Hawesville lease in November 2026 (`08-what-lenders-recover-when-gpu-loans-default.txt`, `17-state-of-the-neoclouds-2026.txt`).

**Advance-Rate Rule:** A pledged NVIDIA capacity backstop can raise a loan's **cash-flow (cash coming in vs. debt due) limit** if it matches loan tenor and covers debt service—but it does **nothing** for **financed servers liquidation value at default**, which requires independent Residual Value Insurance (`22-nvidia-s-financing-backstops.txt`).

---

## 2. The Four-Layer GPU Cluster Insurance Stack & Hidden Coverage Gaps
Because a colocation facility's property policy covers **only the building shell and never tenant servers**, every financed cluster requires four distinct, non-overlapping protections (`26-insurance-for-gpu-clusters.txt`):

1. **All-Risk Property / fire-and-storm / Inland Marine Insurance:**
   - *Terminology precision:* **Inland Marine** is the insurance class; **fire-and-storm (Electronic Data Processing)** is the form written for computers; **All-Risk** means *every physical cause of loss is covered unless explicitly excluded* (fire, burst liquid-cooling pipe, sprinkler discharge, power surge, theft)—putting the burden of proof on the insurer.
   - *Surplus Lines & "Crypto Mining" Classification:* Because many carriers still lack an AI-cluster SIC code, policies are frequently placed on **surplus lines** (non-admitted, no state guaranty fund—requiring A.M. Best / Moody's strength checks plus state surplus lines tax, e.g., ~3% in CA) under a *"Crypto Mining Operation"* checking and pricing class.
   - *Replacement Cost vs. ACV:* Always bind **Replacement Cost**, never Actual Cash Value (ACV), which can slash a $400k 2-year-old server to $150k. Watch the **80% coinsurance clause**: if hardware prices spike (e.g., Dec 2025 memory shortage) and your schedule falls below 80% of replacement cost, the insurer cuts **every** claim proportionally—even small partial losses.
   - *Line-by-Line Equipment Schedule:* Unscheduled gear is uninsured. Example small-cluster fire-and-storm schedule (`26-insurance-for-gpu-clusters.txt`): 4x 8-GPU HGX H100 ($350k cap = $1.4M), 2x HPE DL380 ($36k), 3x Supermicro NVMe storage ($84k), 4x NVIDIA QM9700 NDR InfiniBand switches ($100k), 2x Arista 7050CX3 ($9k), UFM appliance ($35k), Palo Alto PA-450 ($18k), cables/optics ($18k).
   - *Standard Exclusions:* Wear and tear, **mechanical/electrical internal breakdown** (requires separate Equipment Breakdown insurance or OEM warranty), intentional acts, and terrorism (requires a **TRIA** rider—reauthorized through Dec 31, 2027—typically adding **~4%** of base premium, covering certified acts of terrorism).
   - *State Catastrophe Deductibles (on a $36M cluster):*
     - **Florida / Gulf Coast (Hurricane/Windstorm):** Often excluded or **2%–5% percentage deductible** (**$720k–$1.8M out-of-pocket** before payout; FL Stat. § 627.701).
     - **California (Earthquake):** Separate policy with **10%–15% deductible** (**$3.6M–$5.4M out-of-pocket**).
     - **Ashburn, VA** costs markedly less to insure than Miami or San Jose.
2. **Transit (Shipper's Interest) Insurance:** Property cover does not begin until servers arrive at the scheduled data center. Per day, transit risk is **4x–6x** property risk (trucks, forklifts, loading docks)—a single shipment often costs **~50% of a full year's property premium**. Always verify **FOB Origin** (buyer bears risk at factory gate) vs. **FOB Destination**, and avoid relying on slow vendor motor-cargo policies.
3. **OEM Warranty (Not Insurance):** Covers manufacturing defects only (1–3 years); standard RMA takes **7–14 business days**, expedited 3–5 days, advance replacement next business day.
4. **Residual Value Insurance (resale-price insurance):** The **only** tool that insures against market-driven price drops at covered trigger dates (`14-residual-value-insurance-primer.txt`). Must be distinguished from **price-accuracy warranties** or **ITAD buyback guarantees** (which carry the vendor's balance-sheet customer or partner risk) and from policies containing market-index crash exclusions.

---

## 3. Circular Financing & Wrong-Way Macro Credit Risk
`newmarketpitch-ai-infrastructure-debt-boom-2026.md` highlights two systemic macro warnings raised in late 2026:
- **IMF Circularity Warning:** Flags transactions where the same dominant chipmaker acts simultaneously as hardware vendor, equity investor, and capacity backstop—recycling capital into demand for its own chips.
- **Moody's 2027–2029 Refinancing Wave (Oct 2026):** Warns of a concentrated wall of leveraged private-credit maturities arriving in 2027–2029.
- **Wrong-Way Risk Mechanics:** In an AI capex slowdown, neocloud utilization, used GPU prices, and chipmaker demand all deteriorate **simultaneously**. A vendor capacity backstop carries maximum wrong-way correlation, whereas an independent, A-rated, reinsured resale-price insurance policy transfers tail risk outside the semiconductor industry group.

### Hard Incentive Boundary: Chip Makers Promise Capacity Usage, Not Lender Principal
A chipmaker's core economic incentive is maximizing shipments of next-generation silicon—which directly obsoletes prior generations. Mistaking vendor capacity backstops or physical property insurance for independent resale-value protection leaves lenders exposed to correlated wrong-way risk across the exact same demand cycle.
