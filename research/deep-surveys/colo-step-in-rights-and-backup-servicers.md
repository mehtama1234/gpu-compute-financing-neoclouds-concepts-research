# Keeping Power On In Place Recovers $89.5M vs. $45.0M Pull-Out — Why Landlord Access Decides Recovery

- **Primary Local Sources:**
  - `raw-material/frontier-sources/amcompute-default-playbook-and-step-in-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`
- **Fundamental Limit:** `boundary_constraint`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

**Why does keeping GPUs powered inside the same data center recover nearly twice as much money as unplugging and hauling them away?** Because AI servers lose their ability to earn daily rent the moment they are unplugged, and moving dense liquid-cooled racks triggers costly rigging, recabling, and months of dead time while the chips continue to lose resale value.

---

## 1. A Equipment Lien Alone Fails When the Landlord Controls the Power Switch and Door Badge
A GPU cluster generates zero cash without continuous megawatt power, liquid cooling, network transit, a valid colocation lease, and live orchestration. Under **11 U.S.C. §362**, a borrower bankruptcy petition immediately imposes an automatic stay halting repossession, lockouts, and account sweeps—and unlike aircraft lenders under **11 U.S.C. §1110** (60-day return unless cured), GPU lenders have no statutory carve-out (`amcompute-default-playbook-and-step-in-2026-12.md`).

Empirical precedent from the 2022–2023 bitcoin-mining defaults (closest proxy, as no public GPU loan foreclosure auction was recorded through Oct 2026) demonstrates a sharp recovery bifurcation:
- **Kept financed servers operating:** **80–100% debt recovery** (Argo/NYDIG 100%, Core Scientific 2024 reorganization notes 80%; comparable to Moody's 1987–2008 defaulted bank loan average of 81%).
- **Repossessed or forced cash liquidation:** **37–65% debt recovery** (Core Scientific/NYDIG 2023 ~65%, Stronghold/NYDIG <59%, Bitfarms/BlockFi 37%), with Core Scientific equipment lenders waiting **6 weeks to 13 months** under bankruptcy stay.

## 2. Three-Party Landlord Entry Agreements Stop Surprise Power Cut-Offs
Many colocation contracts grant the datacenter landlord a **UCC Article 9 security interest** over customer servers with a right to sell within ~3 weeks of cutting power for unpaid rent. Once the colo contract is signed, the landlord has little incentive to waive that lien.

Lenders therefore require a pre-closing tripartite **Financed servers Access Agreement (landlord waiver)** (precedent: Beau Se Jour / Foothill Capital SEC Ex. 10.10, 2003) that:
1. Waives the colocation provider's statutory/contractual landlord lien on financed GPUs.
2. Requires written default notice to the lender within **2 days** and **30 days** before lease termination.
3. Grants the lender cure rights to pay current colo invoices so power stays on, plus **120 days** post-stay occupation/removal at per diem rent.
4. Grants **step-in rights** to assume the colo contract or assign it to a named replacement operator without fresh borrower consent.

## 3. Ready Backup Operators, Escrowed Admin Keys, and Direct Cash Routing Keep Rent Flowing
To keep a take-or-pay customer paying during borrower failure, lenders combine three pre-wired controls:
- **DACA (Deposit Account Control Agreement):** Customer wires payments directly into a lender-controlled account; a payment split routes debt service first before releasing operating surplus.
- **Named Backup Operator with escrowed credentials:** Pre-funded access to BMC/management controllers, network switches, and orchestration planes so the backup operator can instruct colo remote hands and preserve SLA uptime.
- **Contractual handover deadlines:** Sunrun Hera Portfolio 2015-A (SEC Ex. 10.2, 2017) makes a handover >**30 days** an event of default; CoreWeave / OpenAI MSA §10(c) (SEC Ex. 10.24, 2025) lets OpenAI require assignment to a substitute operator within **2 business days** of insolvency.

## 4. Forced Pull-Out Sales Lose Half the Value Unless Backed by a Real Resale-Price Floor
If the customer defaults (30–45 day cure; Compute Default Protection pays up to 1 year; H100 spot rentals fell from >$8/hr in 2023 to $1–2/hr in Aug 2024) and the cluster must be liquidated:
- **UCC §9-610 / §9-612:** Commercially reasonable sale with >=10 days notice.
- **Verification & readiness:** Serial reconciliation against UCC-1 (note Dec 2025 Tricolor auto ABS fraud: $2.2B pledged vs. ~$1.4B real), **NIST SP 800-88 Rev 2** drive sanitization certificates, **NVIDIA DCGM** diagnostics (up to 2.25h per 8-GPU Hopper node), and **BIS May 13, 2025** export-control buyer screening.
- **resale-price insurance claims:** Residual value insurance pays the shortfall below the insured floor (e.g., 20% floor minus 5% sale = 15% claim) only if every maintenance and disposal requirement is satisfied.

## 5. Honest Evidence Boundaries
Recovery percentages (37–65% vs. 80–100%) are drawn from 2022–2023 crypto-mining defaults and non-GPU securitizations (Sunrun, TGI Fridays, Hanjin/Textainer), not completed GPU foreclosures; no public GPU loan auction has yet tested these timelines in Chapter 11.
