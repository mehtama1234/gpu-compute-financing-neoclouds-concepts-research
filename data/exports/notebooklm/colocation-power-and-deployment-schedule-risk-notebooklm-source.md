# gpu-compute-financing-neoclouds-concepts-research — Why can a power delay or building rule sink a funded server deal before it earns a dollar?

# Colocation Contracts, Power Delivery, and Deployment Schedule Risk

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/02`, `06`, `10`, `13`, `25`; `raw-material/frontier-sources/quinn-emanuel-ai-datacenter-litigation-2026.md`).

---

## 1. First-Principles Mechanism: Why a Colocation Contract Is a Revocable License, Not a Lease
Financial spreadsheets routinely treat data-center hosting as a mundane commercial real-estate lease. Review of private U.S. colocation Master Service Agreements (MSAs) reveals a radically different legal reality (`25-how-to-read-colocation-contracts.txt`): **a colocation contract explicitly disclaims any landlord-tenant relationship** and grants a revocable **services license**, leaving the GPU operator as a **licensee** with zero statutory tenant protections.

### Licensee vs. Real-Property Tenant Rights (`25-how-to-read-colocation-contracts.txt`)

| Action / Dispute | As a Colocation Licensee (Standard MSA) | As a Real-Property Tenant |
|---|---|---|
| **Entering your cage** | Provider can enter **at any time** for maintenance or any reason | Landlord restricted from entering without notice/cause |
| **Relocating your GPUs** | Provider can move racks on **5 calendar days' notice—or zero notice**—if replacement space is similar | Landlord cannot touch property without consent |
| **Eviction / Lockout** | Provider revokes license per contract terms, cuts power, changes access codes | Requires formal statutory eviction through courts |
| **Facility failure dispute** | Strictly limited to narrow SLA remedies written in MSA | Statutory rights to withhold rent or repair-and-deduct |

The attached **Service Order Form** locks in exact cabinet/cage counts, kW per rack, Mbps bandwidth, cross-connects, ASHRAE TC 9.9 thermal/humidity ranges, remote hands rates, and non-recurring setup fees.

---

## 2. Power Pricing Traps, Ratchets, and 80% Circuit Headroom
Power is the largest recurring operating cost in a dense GPU deployment (~55% of total colocation bill; racks pulling **40–120+ kW** vs 5–10 kW in legacy enterprise IT). Standard MSAs embed four compounding cost escalators (`25-how-to-read-colocation-contracts.txt`):
1. **CPI + Fixed Margin Escalators:** Common clauses apply **CPI + 2%** annual increases after month 12 even if wholesale electricity stays flat.
2. **Open-Ended Utility Pass-Throughs:** Providers pass through utility rate hikes immediately (or above a 2% cap). On a **2 MW deployment at $150/kW/month ($300,000/month)**, a 10% utility pass-through adds **$30,000/month ($360,000/year)**.
3. **5-Minute Peak Metering & Upward-Only Ratchets:** Providers meter power in **5-minute intervals**. Exceeding committed kW triggers overage charges; worse, many contracts **auto-ratchet** the committed power floor permanently upward if overages exceed 10% in any single month—the bill climbs and **never comes back down**.
4. **80% A/B Redundant Feed Limit:** On dual A/B power feeds, consumption cannot exceed **80% of either feed's rating** (so one feed can carry 100% if the other trips). Exceeding 80% voids the provider's outage liability and caps real rack density.

---

## 3. SLA Credits, 3-Month Liability Caps, and the $25M Exposure Gap
- **Asymmetric SLA Formulas:** Credit formulas vary by **~6x** for identical downtime—from *1 hour of fee credited per 15 minutes of outage* to *1 day of fee credited per hour of outage*. All reviewed MSAs cap total credits at **100% of the monthly fee for the affected circuit**, forbid rollover, and require ticket/written claims within **1–10 business days** or credits are forfeited. Credits never compensate for failed training runs or downstream customer SLA breaches.
- **3-Month Liability Cap vs. $25M Hardware:** Standard MSAs cap the colocation provider's **total cumulative liability at the fees paid in the preceding 3 months** and exclude all consequential damages under *"as-is / all faults"* disclaimers. On a $300k/month bill, the provider's maximum liability is **$900,000**—even if negligence destroys **$25,000,000 of GPU servers** (`25-how-to-read-colocation-contracts.txt`).
- **Mandatory Customer Insurance Shift:** MSAs mandate Commercial General Liability ($1M/occurrence + $1M umbrella), All-Risk Property at replacement cost, and Workers' Comp, naming the colo as **additional insured**, **primary**, with **30-day cancellation notice** and **waiver of subrogation** (barring your insurer from suing the colo for losses it caused).

---

## 4. Early Termination, Auto-Renewal Traps & UCC Article 9 Seizure
- **Accelerated Liquidated Damages:** Early termination for anything other than provider breach accelerates **100% of remaining monthly fees** ($300k/mo x 18 months left = **$5.4M due immediately**).
- **Auto-Renewal Cliff:** Missing the **30–60 day** written cancellation window auto-renews a 36-month contract for **another full 36 months**. Deployments of 10+ cabinets also require a decommissioning plan 30 days ahead, or the provider bills move-out at punitive market rates.
- **UCC Article 9 Seizure & Surplus Retention:** Many U.S. colocation MSAs grant the facility a **UCC Article 9 security interest** in all tenant servers. Upon missed payment, the provider can cut power and change locks -> move equipment **7 days later** -> sell everything **14 days later** (~3 weeks total) and delete all data. The most predatory clauses allow the provider to **retain 100% of sale proceeds**—meaning a colo selling a **$25M GPU cluster** to collect **$900k** in unpaid rent could legally keep the surplus unless the clause is struck!

---

## 5. Serial Deployment Schedule Risk & Negotiating the Lender Access Package
Deploying a GPU cluster is a **serial critical path** (`10-gpu-deployment-and-schedule-risk.txt`, `quinn-emanuel-ai-datacenter-litigation-2026.md`):
`Utility Substation & Switchgear -> Liquid-Cooling Fit-Out -> OEM Delivery (8 wks–3 mos) -> Cabling & Burn-In -> Offtaker Acceptance (RFS)`

Because debt drawn for OEM deposits (20%–30% upfront) and fit-out accrues interest daily while colocation standby fees run, a 45–60 day utility slip burns millions in negative carry and can breach the offtake contract's outside delivery cutoff—giving the customer a penalty-free exit (as highlighted in CoreWeave's Nov 2025 developer-delay guidance cut and Quinn Emanuel's March 2026 litigation alert).

### Non-Negotiable Pre-Signing Checklist for Operators & Lenders (`25-how-to-read-colocation-contracts.txt`, `06-gpu-loan-default-playbook.txt`)
1. **Financed servers Access Agreement (Landlord Waiver):** Signed *before* MSA execution—waives colo's UCC Article 9 lien, requires **2-day default notice** to lender, grants **lender cure & step-in rights** (assignable to a named Backup Operator without borrower consent), and guarantees a 90–120 day removal window at per-diem rent.
2. **Power Rate Caps & Ratchet Removal:** Cap annual escalators and eliminate permanent upward-only power ratchets.
3. **Surplus Return & Shorter Notice:** Require return of any foreclosure surplus and shorten auto-renewal notice from 30–60 days to 14 days.

### Fundamental Limit (`waiting_or_movement`)
Physical substation energization, high-density liquid-cooling retrofits, and serial commissioning impose rigid waiting times before revenue begins; coupled with revocable licensee status and UCC Article 9 colo liens, schedule delays directly convert funded projects into negative-carry defaults.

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
- **Source:** `research/deep-surveys/colocation-power-and-deployment-schedule-risk.md` (SHA-256: `047d045385a64289…`)
- **What proof does not establish:** Private U.S. colocation MSA reviews and litigation alerts do not establish that every facility operator will exercise rack-relocation clauses in practice, only that the legal right exists absent lender amendments.
