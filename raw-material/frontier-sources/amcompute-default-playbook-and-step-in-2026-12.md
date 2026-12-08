# Primary Source Extract: American Compute — GPU Loan Default Playbook, Colo Step-In Rights & Backup Operators

- **Source URLs:**
  - `https://www.amcompute.com/blog/gpu-loan-default-playbook` (Bernie Margulies, CEO & AC Research, Oct 13, 2026)
  - `https://www.amcompute.com/solutions/backup-operator`
  - `https://www.amcompute.com/blog/colocation-step-in-rights-gpu-lenders` (Nov 13, 2026, search excerpt)
  - `https://www.amcompute.com/glossary/take-or-pay` (search excerpt)
- **Publisher:** American Compute, Inc.
- **Inspected Date:** 2026-12-08
- **Inspection Scope:** `complete_source_read` (Default Playbook) + `selected_sections_read` (Step-In / Take-or-Pay)

## 1. Automatic Stay & Comparable Recovery Evidence
- Under **11 U.S.C. §362**, filing bankruptcy halts repossession, lockouts, account sweeps, and remote shut-offs immediately. Unlike aircraft lenders under **11 U.S.C. §1110** (60-day return unless airline cures), GPU lenders have no statutory carve-out.
- Core Scientific's equipment lenders waited 6 weeks (negotiated return) to 13 months (reorganization plan).
- No public GPU-backed loan foreclosure auction was recorded as of Oct 2026; 2022–2023 bitcoin-mining defaults are the closest empirical precedent:

| Case | Outcome | Recovery (% of Debt) |
|---|---|---:|
| Argo / NYDIG (2022) | Sold Helios site, repaid NYDIG | 100% |
| Core Scientific lenders (2024) | New 5-year notes (80% of claim) or equity | 80% |
| Core Scientific / NYDIG (2023) | Repossessed 27,403 miners ($38.6M debt) | ~65% |
| Stronghold / NYDIG (2022) | Repossessed ~26,200 miners ($67.4M debt) | <59% |
| Bitfarms / BlockFi (2023) | Quick cash payoff | 37% |
| Moody's defaulted bank loan benchmark (1987–2008) | Historical average | 81% |

- **Key finding:** Lenders whose collateral kept operating recovered **80–100%**; lenders who repossessed machines or took forced cash payoffs recovered **37–65%**.

## 2. Colocation Step-In Rights & Collateral Access Agreements
- A GPU cluster earns revenue only with continuous power, cooling, network, a colocation contract, and an operator.
- Some colocation contracts grant the colo provider a UCC Article 9 security interest over customer equipment with a right to sell within ~3 weeks of cutting power.
- Lenders must negotiate a tripartite **Collateral Access Agreement (landlord waiver)** *before* closing (precedent: Beau Se Jour / Foothill Capital SEC Ex. 10.10, 2003): waives colo lien, requires default notice to lender within **2 days** and **30 days** before termination, grants cure rights to keep power on, allows **120 days** post-stay occupation/removal at per diem rent, and grants **step-in rights** to assume or assign the colo contract to a named replacement operator without fresh borrower consent.

## 3. Backup Operator & DACA Payment Routing
- **DACA (Deposit Account Control Agreement):** Offtaker pays directly into a lender-controlled collection account; payment split routes debt service to lenders before releasing remainder to the operator.
- **Backup Operator:** Named at funding with escrowed management-controller, network, and orchestration credentials to instruct remote hands and keep the offtaker served during operator default.
- **Precedents:** Sunrun Hera Portfolio 2015-A (SEC Ex. 10.2, 2017) makes a handover >**30 days** an event of default; CoreWeave / OpenAI MSA §10(c) (SEC Ex. 10.24, 2025) lets OpenAI require assignment to a substitute operator within **2 business days** of insolvency; FTI Consulting stepped in as successor manager for TGI Fridays 2 months before its 2024 Chapter 11 filing.

## 4. Offtaker Default, Liquidation & Operational Guardrails
- **Offtaker cure:** 30–45 days; Compute Default Protection pays up to 1 year of missed payments; H100 hourly rentals fell from >$8/hr (2023) to $1–2/hr on short-term auctions (Aug 2024). Under 11 U.S.C. §365, a bankrupt offtaker can reject the contract, leaving an unsecured claim.
- **UCC Article 9 liquidation (§9-610 / §9-612):** Commercially reasonable sale with >=10 days notice; serial reconciliation to UCC-1 (note Dec 2025 Tricolor auto ABS fraud: $2.2B pledged vs. ~$1.4B real); drive sanitization under **NIST SP 800-88 Rev 2**; **NVIDIA DCGM** diagnostics (up to 2.25 hours per 8-GPU Hopper node); **BIS May 13, 2025** export-control buyer screening.
- **Residual Value Insurance (RVI):** Covers shortfall below insured floor (e.g., 20% floor minus 5% sale = 15% claim) only if disposal procedure and maintenance covenants are strictly followed.
