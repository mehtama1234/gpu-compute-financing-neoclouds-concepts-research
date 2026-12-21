# gpu-compute-financing-neoclouds-concepts-research — Why does owning the legal lien on GPUs still lose half the loan if the power gets cut?

# Deep Survey: Colocation Step-In Rights, Backup Servicers, and the GPU Loan Default Playbook

- **Primary Local Sources:**
  - `raw-material/frontier-sources/amcompute-default-playbook-and-step-in-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`
- **Fundamental Limit:** `boundary_constraint`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## 1. Why a First-Lien UCC-1 Alone Fails in Neocloud Default
A GPU cluster generates zero cash without continuous megawatt power, liquid cooling, network transit, a valid colocation lease, and live orchestration. Under **11 U.S.C. §362**, a borrower bankruptcy petition immediately imposes an automatic stay halting repossession, lockouts, and account sweeps—and unlike aircraft lenders under **11 U.S.C. §1110** (60-day return unless cured), GPU lenders have no statutory carve-out (`amcompute-default-playbook-and-step-in-2026-12.md`).

Empirical precedent from the 2022–2023 bitcoin-mining defaults (closest proxy, as no public GPU loan foreclosure auction was recorded through Oct 2026) demonstrates a sharp recovery bifurcation:
- **Kept financed servers operating:** **80–100% debt recovery** (Argo/NYDIG 100%, Core Scientific 2024 reorganization notes 80%; comparable to Moody's 1987–2008 defaulted bank loan average of 81%).
- **Repossessed or forced cash liquidation:** **37–65% debt recovery** (Core Scientific/NYDIG 2023 ~65%, Stronghold/NYDIG <59%, Bitfarms/BlockFi 37%), with Core Scientific equipment lenders waiting **6 weeks to 13 months** under bankruptcy stay.

## 2. Colocation Contract Traps & Tripartite Step-In Rights
Many colocation contracts grant the datacenter landlord a **UCC Article 9 security interest** over customer servers with a right to sell within ~3 weeks of cutting power for unpaid rent. Once the colo contract is signed, the landlord has little incentive to waive that lien.

Lenders therefore require a pre-closing tripartite **Financed servers Access Agreement (landlord waiver)** (precedent: Beau Se Jour / Foothill Capital SEC Ex. 10.10, 2003) that:
1. Waives the colocation provider's statutory/contractual landlord lien on financed GPUs.
2. Requires written default notice to the lender within **2 days** and **30 days** before lease termination.
3. Grants the lender cure rights to pay current colo invoices so power stays on, plus **120 days** post-stay occupation/removal at per diem rent.
4. Grants **step-in rights** to assume the colo contract or assign it to a named replacement operator without fresh borrower consent.

## 3. Warm Backup Operators, Escrowed Credentials, and DACA Routing
To keep a take-or-pay customer paying during borrower failure, lenders combine three pre-wired controls:
- **DACA (Deposit Account Control Agreement):** Customer wires payments directly into a lender-controlled account; a payment split routes debt service first before releasing operating surplus.
- **Named Backup Operator with escrowed credentials:** Pre-funded access to BMC/management controllers, network switches, and orchestration planes so the backup operator can instruct colo remote hands and preserve SLA uptime.
- **Contractual handover deadlines:** Sunrun Hera Portfolio 2015-A (SEC Ex. 10.2, 2017) makes a handover >**30 days** an event of default; CoreWeave / OpenAI MSA §10(c) (SEC Ex. 10.24, 2025) lets OpenAI require assignment to a substitute operator within **2 business days** of insolvency.

## 4. Worst-Case UCC Article 9 Liquidation & resale-price insurance Floor Discipline
If the customer defaults (30–45 day cure; Compute Default Protection pays up to 1 year; H100 spot rentals fell from >$8/hr in 2023 to $1–2/hr in Aug 2024) and the cluster must be liquidated:
- **UCC §9-610 / §9-612:** Commercially reasonable sale with >=10 days notice.
- **Verification & readiness:** Serial reconciliation against UCC-1 (note Dec 2025 Tricolor auto ABS fraud: $2.2B pledged vs. ~$1.4B real), **NIST SP 800-88 Rev 2** drive sanitization certificates, **NVIDIA DCGM** diagnostics (up to 2.25h per 8-GPU Hopper node), and **BIS May 13, 2025** export-control buyer screening.
- **resale-price insurance claims:** Residual value insurance pays the shortfall below the insured floor (e.g., 20% floor minus 5% sale = 15% claim) only if every maintenance and disposal requirement is satisfied.

## 5. Evidence Boundaries
Recovery percentages (37–65% vs. 80–100%) are drawn from 2022–2023 crypto-mining defaults and non-GPU securitizations (Sunrun, TGI Fridays, Hanjin/Textainer), not completed GPU foreclosures; no public GPU loan auction has yet tested these timelines in Chapter 11.

---

# Why does owning the legal lien on GPUs still lose half the loan if the power gets cut?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** power, keys, landlord, switch, pause

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why can a lender with first legal claim on a room full of servers still lose half its money when the operator goes broke?

Servers earn zero cash without steady power, network access, and someone holding the keys to run them. If an operator goes broke, a court pause freezes repossession and the landlord can cut power or claim the gear. A pre-signed switch to a backup team keeps the buyer paying. The answer changes if the landlord never waived its claim before closing.

## 5-Rung Why-Ladder (Fundamental Limit: `boundary_constraint`)
1. **What changed:** Institutional GPU lenders now wire tripartite Collateral Access Agreements (waiving landlord liens, requiring 2-day default notice, and granting step-in cure rights), DACA payment splits, and named Backup Operators with escrowed credentials before funding.
2. **Why it helps:** Keeping power on and handing control to a pre-approved backup operator preserves the offtaker's live workload and cash flow instead of forcing a bankruptcy stay and distressed hardware sale.
3. **Why that matters:** It addresses a hard physical and legal boundary constraint: GPU lenders have no Section 1110 aircraft carve-out from the 11 U.S.C. §362 automatic stay, and 2022–2023 mining precedents show operating recoveries of 80%–100% versus only 37%–65% when machines are pulled and sold.
4. **Simple picture:** Imagine financing a fleet of refrigerated trucks parked inside a locked yard; if the trucking firm fails and the yard owner chains the gate and unplugs the power, the cargo spoils before you ever get a court order to tow the trucks away.
5. **What would disprove it:** Compare debt recovery rates in distressed compute defaults where clusters remain energized under a backup operator versus defaults where power is shut off and servers are de-installed for UCC Article 9 auction; if de-installed auctions match or beat operating recoveries net of stay duration, the step-in mechanism is falsified.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A solar-farm lender names a backup maintenance company at closing with keys to the substation so electricity keeps flowing to the utility if the original developer goes bankrupt.
- **Where the analogy breaks:** Unlike a solar farm connected to one utility grid, a GPU cluster relies on a third-party colocation landlord who may hold a competing contractual lien and on sensitive customer data requiring NIST SP 800-88 drive wiping and BIS export screening if sold.
- **Boundary / counterexample:** Step-in rights work cleanly before a bankruptcy filing; once Chapter 11 is filed, 11 U.S.C. §362 halts unilateral self-help and requires debtor agreement or a court order for backup handover.
- **Transfer puzzle:** A lender finances $40M of automated vertical-farming racks inside a leased industrial warehouse with a five-year grocery supply contract, filing a first-priority UCC-1 on the racks but skipping a landlord waiver and backup grower. When the farming startup runs out of cash and misses warehouse rent, the landlord threatens to shut off electricity in 72 hours. *Why does the lender's UCC-1 fail to protect its recovery here, and what three pre-closing controls would have preserved the grocery contract?*
  - *Strong answer:* Explains that cutting power kills the crops and breaches the grocery contract immediately, forcing a distressed rack sale (and a bankruptcy filing would freeze repossession); identifies a pre-signed landlord waiver with cure/step-in rights, a named backup operator with escrowed controls, and a DACA collection account as the three missing protections.
  - *Common misconception:* Assumes the lender can simply walk into the warehouse with its UCC-1 filing, unbolt the racks, and sell them for full loan value.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Collateral Access Agreement (Landlord Waiver)** (the pre-signed landlord deal waiving building liens and giving the lender notice and power-cure rights), **Backup Operator & Escrowed Credentials** (the standby team holding the keys to keep servers running if the borrower fails), **11 U.S.C. §362 Automatic Stay (No §1110 Carve-Out)** (the bankruptcy pause that stops server repossession without the 60-day rule aircraft lenders get)
- **Source:** `research/deep-surveys/colo-step-in-rights-and-backup-servicers.md` (SHA-256: `4262488f7a783b76…`)
- **What proof does not establish:** Empirical recovery bands (80%–100% operating vs. 37%–65% repossessed) come from 2022–2023 bitcoin-mining defaults and non-GPU securitizations because no public GPU-backed loan foreclosure auction had been completed through October 2026.
