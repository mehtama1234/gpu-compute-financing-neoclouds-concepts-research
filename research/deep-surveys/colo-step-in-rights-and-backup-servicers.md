# Keeping Power On In Place Recovers $89.5M vs. $45.0M Pull-Out — Why Landlord Access Decides Recovery

- **Verified Local Sources:** `raw-material/frontier-sources/amcompute-default-playbook-and-step-in-2026-12.md`, `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## Start From Scratch (30-Second Plain Summary)
An AI server rack unplugged on a loading dock earns **$0 a day**. To keep earning rent, it needs continuous megawatt power, liquid cooling, fiber internet, a paid room contract, and trained staff. When a cloud operator runs out of cash, lenders who keep the machines running inside the room recover **80%–100%** of what they are owed (about **$89.5M** on a $100M case). Lenders forced to unplug racks and sell them off recover only **37%–65%** (about **$45.0M**).

## Why Does a Standard Equipment Lien Fail When an Operator Stops Paying?
A paper claim on the physical machines does not give the lender the building badge, the power switch, or the admin passwords:
1. **Landlords hold the door key:** Many data-center room contracts let the landlord cut power and claim a right to sell unpaid tenant servers within roughly **3 weeks**.
2. **Court freezes block fast repossession:** Under U.S. bankruptcy law (`11 U.S.C. §362`), a bankruptcy filing freezes repossession immediately. Unlike airplane lenders (`11 U.S.C. §1110`), who get machines back in **60 days** unless paid, AI server lenders have no fast-track rule.
3. **Past defaults prove the split:** In the 2022–2023 computing-farm defaults (the closest real-world record through October 2026), keeping racks running recovered **80%–100%** (Argo/NYDIG 100%, Core Scientific 2024 reorganization notes 80%), while forced pull-out sales recovered **37%–65%** (Core Scientific/NYDIG 2023 ~65%, Stronghold/NYDIG under 59%, Bitfarms/BlockFi 37%).

## Why Does It Break in the Real World?
- **Waiting until trouble starts is too late:** Once the room contract is signed, the building owner has zero reason to give up its right to lock the doors or cut power.
- **Missing passwords stall handover:** Without pre-saved server admin keys and a ready backup team, even a lender who gains building access cannot safely restart customer workloads.
- **Court freezes burn value every month:** Core Scientific equipment lenders waited **6 weeks to 13 months** during bankruptcy while hardware prices fell.

## Why Is It Hard to Fix? (The Hard Legal and Physical Wall)
Three separate parties — the borrower, the building owner, and the lender — control three separate parts of the same machine (the contracts, the power room, and the money). If all three do not sign clear handover rules before Day 1, the lender cannot legally enter the room or pay the power bill directly when the borrower fails.

## Direct Fix & What Would Prove This Wrong
- **Direct fix:** Before wiring dollar one, sign a three-party landlord access agreement (waiving the landlord's right to seize servers, giving the lender notice within **2 days** and **30 days** before shutoff, plus a **120-day** removal window), pre-name a backup operator with escrowed admin keys who can take over within **30 days**, and route customer rent directly into a lender-controlled bank account.
- **What Would Prove This Wrong:** If forced pull-out auctions of unplugged AI server clusters consistently recovered 80%–100% of remaining debt without landlord access agreements or backup operators.

## Honest Evidence Boundaries
- Through October 2026, no public foreclosure auction of a major AI server loan had occurred; recovery percentages come from verified 2022–2023 computing-farm defaults and public legal precedents cited in the local source files.
- A live partner recovery rehearsal with named building owners and backup operators remains an open real-world check.
