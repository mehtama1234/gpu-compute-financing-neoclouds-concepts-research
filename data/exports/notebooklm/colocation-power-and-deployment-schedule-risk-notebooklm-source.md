# gpu-compute-financing-neoclouds-concepts-research — Why can a power delay or building rule sink a funded server deal before it earns a dollar?

# Colocation Contracts, Power Delivery, and Deployment Schedule Risk

## Provenance & Pinned Local Sources
- `raw-material/extracted/02-where-gpu-deals-break-our-diligence-deck.txt` (American Compute, Where GPU Deals Break)
- `raw-material/extracted/10-gpu-deployment-and-schedule-risk.txt` (American Compute, GPU Deployment and Schedule Risk)
- `raw-material/extracted/13-gpu-finance-glossary.txt` (American Compute, GPU Finance Glossary)
- `raw-material/extracted/25-how-to-read-colocation-contracts.txt` (American Compute, How to Read Colocation Contracts for GPU Clusters)
- `raw-material/frontier-sources/quinn-emanuel-ai-datacenter-litigation-2026.md` (Quinn Emanuel Client Alert, Mar 2026)

---

## 1. First-Principles Mechanism: A Colocation MSA Is a License, Not a Lease
Financial models often treat data-center colocation as a stable, utility-like real-estate lease. Review of private U.S. colocation Master Service Agreements (MSAs) proves the opposite (`25-how-to-read-colocation-contracts.txt`):
- **Explicit Disclaimer of Tenancy:** Colocation contracts explicitly disclaim any landlord-tenant relationship and declare themselves services licenses, not leases of real property.
- **Unilateral Provider Rights:** Because the operator is a **licensee** rather than a tenant, the facility provider can enter the cage at any time for maintenance or any reason, and can relocate the operator's racks on **five days' notice—or none at all**—without tenant eviction protections.
- **Service Order Form Granularity:** The attached Service Order Form locks in cabinet/cage counts, power commitment in kW per rack, and bandwidth in Mbps—meaning an operator cannot unilaterally upgrade from air-cooled Hopper racks to high-density liquid-cooled Blackwell racks without renegotiating power and cooling infrastructure.

## 2. Serial Critical-Path Schedule Risk
Deploying a financed GPU cluster is a **serial critical path** (`10-gpu-deployment-and-schedule-risk.txt`, `02-where-gpu-deals-break-our-diligence-deck.txt`):
1. Utility substation & transformer energization
2. Facility power & liquid-cooling fit-out
3. OEM server manufacturing & InfiniBand delivery
4. Rack-and-stack, optical cabling, and cluster burn-in testing
5. Offtaker acceptance testing & billing start date (RFS — Ready for Service)

Because these five stages execute sequentially, a 60-day slip in utility switchgear or liquid-cooling manifolds delays the entire revenue start date by 60 days while **interest on drawn construction/equipment debt accrues immediately**.

## 3. Where Deals Break: Delivery-Date Termination & Tri-Party Access
`quinn-emanuel-ai-datacenter-litigation-2026.md` highlights that missed delivery dates are a primary litigation trigger in AI data-center financing:
- If deployment slips past the offtake contract's outside delivery date and cure period, the customer can terminate penalty-free or claim liquidated damages—leaving the SPV holding energized hardware with zero contracted revenue.
- Without a **tri-party lender access / step-in agreement** signed by the colocation provider, a borrower default on colocation bills lets the facility suspend power or assert warehouseman/contractual liens over the lender's GPUs.

## 4. Fundamental Limit
**`waiting_or_movement`**: Physical power delivery, cooling retrofits, and serial commissioning impose rigid waiting times before a cluster can earn its first dollar; every week of schedule slip burns non-recoverable interest and narrows the buffer before offtaker cancellation cutoffs trigger.

---

# Why can a power delay or building rule sink a funded server deal before it earns a dollar?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** guest, power, line, delay, cutoff

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why can waiting on building power or cooling break a fully funded server project before customers ever log in?

A server owner sits in a third-party building as a guest without normal tenant rights, waiting in a strict line for power and cooling. Every week of delay burns loan interest while earning nothing. The answer changes only if the schedule buffer beats the buyer cancellation cutoff.

## 5-Rung Why-Ladder (Fundamental Limit: `waiting_or_movement`)
1. **What changed:** Underwriters stopped treating colocation space as a fungible utility lease and began auditing license-vs-lease terms, power commissioning schedules, and tri-party lender access agreements.
2. **Why it helps:** Mapping serial deployment steps (substation power, liquid cooling, server delivery, cabling, burn-in) alongside colocation license terms exposes exact failure dates before capital is drawn.
3. **Why that matters:** Serial physical waiting times cannot be compressed after equipment ships: a 60-day power or cooling delay pushes revenue past debt-service dates and can trigger penalty-free customer cancellation.
4. **Simple picture:** Imagine opening a restaurant inside a mall food court where you have a revocable stall pass instead of a lease, the oven arrives on day one, and the mall delays wiring the gas line past your catering client's cancellation date.
5. **What would disprove it:** Compare funded AI cluster projects with utility substation delays exceeding offtake cure windows against on-time deployments; if delayed projects never lose customer contracts or accrue negative carry, the serial-schedule claim is falsified.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A cold-storage food company puts refrigerated lockers in a shared warehouse under a revocable services pass; if the warehouse delays installing high-voltage power past the grocery chain's start date, the chain cancels the contract.
- **Where the analogy breaks:** Standard refrigerated lockers can be trucked to another warehouse within days, whereas high-density liquid-cooled AI racks require specialized 120kW+ facility plumbing that only a handful of sites possess.
- **Boundary / counterexample:** Pre-energized turnkey sites with existing liquid-cooling capacity and signed tri-party lender access agreements sharply reduce schedule risk, though they typically command higher colocation fees.
- **Transfer puzzle:** A battery-swap network places automated charging cabinets inside a highway rest-stop chain under a revocable vendor pass. Utility transformer delivery slips by 90 days while equipment loan interest runs and the fleet customer's 60-day launch cutoff expires. *What two risks hit the lender simultaneously at day 61, and what pre-funding condition would have prevented them?*
  - *Strong answer:* Identifies both negative interest carry during the power wait and loss of the fleet customer's contract at the 60-day cutoff (compounded by revocable site access); specifies funding equipment drawdowns only after utility energization or aligning the cutoff and tri-party access agreement.
  - *Common misconception:* Assumes having the physical cabinets delivered on time means the project is safe from schedule default.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Colocation Services License (vs Real-Property Lease)** (the guest pass that lets the building enter or move racks without tenant eviction protections), **Ready-for-Service (RFS) Critical Path** (the strict serial line of power, cooling, and testing steps before billing starts), **Tri-Party Lender Access / Step-In Agreement** (the contract letting lenders keep power on and enter the cage if the operator defaults)
- **Source:** `research/deep-surveys/colocation-power-and-deployment-schedule-risk.md` (SHA-256: `4b83a101c75877fb…`)
- **What proof does not establish:** Private U.S. colocation MSA reviews and litigation alerts do not establish that every facility operator will exercise rack-relocation clauses in practice, only that the legal right exists absent lender amendments.
