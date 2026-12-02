# Loan Defaults, Bankruptcy Automatic Stay, and Lender Recovery Mechanics

## Provenance & Pinned Local Sources
- `raw-material/extracted/06-gpu-loan-default-playbook.txt` (American Compute, GPU Loan Default Playbook)
- `raw-material/extracted/08-what-lenders-recover-when-gpu-loans-default.txt` (American Compute, What Lenders Recover When GPU Loans Default)
- `raw-material/extracted/23-risk-management-for-gpu-loans.txt` (American Compute, Risk Management for GPU Loans)
- `raw-material/extracted/24-what-happens-if-a-neocloud-fails.txt` (American Compute, What Happens When a Neocloud Goes Bankrupt)
- `raw-material/frontier-sources/quinn-emanuel-ai-datacenter-litigation-2026.md` (Quinn Emanuel Client Alert, Mar 2026)

---

## 1. First-Principles Mechanism: Why Repossession Cannot Outrun Depreciation
Many first-time GPU lenders assume a senior secured lien lets them walk into a data center on day 1 of default, unplug the servers, and sell them to recover principal. Bankruptcy law and physical logistics make that assumption false.

The moment a distressed neocloud files Chapter 11, the **statutory automatic stay** (11 U.S.C. § 362) triggers instantly with no hearing (`24-what-happens-if-a-neocloud-fails.txt`). It legally forbids:
1. **No self-help:** Lenders cannot pull servers, disable remote management, or tell the colocation provider to lock the cage.
2. **No cash sweeps:** Lenders cannot sweep operating accounts without bankruptcy-court approval.
3. **No late perfection:** Any UCC-1 financing statement not properly perfected prior to filing generally cannot be fixed post-petition.
4. **No colocation lockout:** The stay binds the colocation facility too, keeping power running while legal proceedings unfold.

## 2. Historical Precedent & Time-in-Stay Decay
Hardware-credit history provides a direct empirical benchmark (`24-what-happens-if-a-neocloud-fails.txt`):
- **Core Scientific (2022–2024):** Stopped paying equipment lenders on **October 26, 2022**, filed Chapter 11 on **December 21, 2022**, and kept running the financed compute machines in its own facilities until emerging on **January 23, 2024**—roughly **15 months** during which equipment lenders could not seize and liquidate collateral.
- **Adequate Protection Pays for Decline, Not Delay:** Bankruptcy courts grant "adequate protection" payments only to compensate for proven post-petition depreciation of the collateral's value—not for the lost opportunity cost of delay or the friction of unwinding a cluster.

## 3. Physical & Operational Friction in Liquidation
Even after a lender obtains lift-stay relief or negotiates a consensual surrender (`06-gpu-loan-default-playbook.txt`, `08-what-lenders-recover-when-gpu-loans-default.txt`):
- **Colocation cure ransom:** If the neocloud fell behind on colocation power bills, the lender often has to negotiate access agreements or pay cure costs to keep hardware energized and accessible.
- **De-installation & re-testing drag:** Unracking liquid-cooled or InfiniBand-fabric servers, palletizing, insuring transit, wiping drives, burn-in testing, and remarketing typically consumes months and incurs heavy friction costs (often 10–20% of gross resale value).
- **Double-hit recovery math:** If an H100/B200 cluster loses ~2.5–3.5% of secondary-market value per month during a 12-month bankruptcy + remarketing cycle, a loan originated at 70% LTV can easily suffer 30–50% net principal loss once legal fees, cure costs, and generational price drops compound.

## 4. Fundamental Limit
**`feedback_or_delay`**: Legal bankruptcy stays, colocation access disputes, and physical unracking/remarketing insert a 6–18 month enforcement delay on top of a rapidly depreciating asset; because hardware value decays continuously during that legal freeze, enforcement latency itself directly erodes lender recovery.
