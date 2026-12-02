# Why can a power delay or building rule sink a funded server deal before it earns a dollar? — Clean Companion Writeup

> **Domain:** `gpu-compute-financing-neoclouds-concepts-research` · **Fundamental Limit:** `waiting_or_movement` · **Status:** `draft_awaiting_meaning_review`

## 1. Plain-Language Takeaway
**Puzzle:** Why can waiting on building power or cooling break a fully funded server project before customers ever log in?

A server owner sits in a third-party building as a guest without normal tenant rights, waiting in a strict line for power and cooling. Every week of delay burns loan interest while earning nothing. The answer changes only if the schedule buffer beats the buyer cancellation cutoff.

## 2. 5-Rung Why-Ladder
1. **What changed:** Underwriters stopped treating colocation space as a fungible utility lease and began auditing license-vs-lease terms, power commissioning schedules, and tri-party lender access agreements.
2. **Why it helps:** Mapping serial deployment steps (substation power, liquid cooling, server delivery, cabling, burn-in) alongside colocation license terms exposes exact failure dates before capital is drawn.
3. **Why that matters:** Serial physical waiting times cannot be compressed after equipment ships: a 60-day power or cooling delay pushes revenue past debt-service dates and can trigger penalty-free customer cancellation.
4. **Simple picture:** Imagine opening a restaurant inside a mall food court where you have a revocable stall pass instead of a lease, the oven arrives on day one, and the mall delays wiring the gas line past your catering client's cancellation date.
5. **What would disprove it:** Compare funded AI cluster projects with utility substation delays exceeding offtake cure windows against on-time deployments; if delayed projects never lose customer contracts or accrue negative carry, the serial-schedule claim is falsified.

## 3. Analogy & Where It Breaks
- **Familiar example:** A cold-storage food company puts refrigerated lockers in a shared warehouse under a revocable services pass; if the warehouse delays installing high-voltage power past the grocery chain's start date, the chain cancels the contract.
- **Where it breaks:** Standard refrigerated lockers can be trucked to another warehouse within days, whereas high-density liquid-cooled AI racks require specialized 120kW+ facility plumbing that only a handful of sites possess.

## 4. Active-Recall Transfer Check
- **Scenario:** A battery-swap network places automated charging cabinets inside a highway rest-stop chain under a revocable vendor pass. Utility transformer delivery slips by 90 days while equipment loan interest runs and the fleet customer's 60-day launch cutoff expires.
- **Question:** *What two risks hit the lender simultaneously at day 61, and what pre-funding condition would have prevented them?*
- **Strong answer:** Identifies both negative interest carry during the power wait and loss of the fleet customer's contract at the 60-day cutoff (compounded by revocable site access); specifies funding equipment drawdowns only after utility energization or aligning the cutoff and tri-party access agreement.
- **Common misconception:** Assumes having the physical cabinets delivered on time means the project is safe from schedule default.
