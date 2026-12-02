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
