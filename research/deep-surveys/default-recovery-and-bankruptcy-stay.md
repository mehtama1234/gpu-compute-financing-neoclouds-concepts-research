# Unlike Airplanes, U.S. Bankruptcy Law Has No 60-Day Fast Track to Get AI Servers Back

- **Verified Local Sources:** `raw-material/extracted/08-what-lenders-recover-when-gpu-loans-default.txt`, `raw-material/frontier-sources/amcompute-default-playbook-and-step-in-2026-12.md`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## Start From Scratch (30-Second Plain Picture)
When an airline stops paying its airplane loan, a special U.S. law gives the lender the plane back in **60 days** unless the airline catches up on rent. AI server loans have **no such fast track**. If a cloud operator files for bankruptcy, a federal court freeze immediately stops the lender from touching the racks or sweeping cash. A **15-month court freeze** on a **$30M** loan burns roughly **$9.41M** in unpaid interest, legal fees, and falling used-chip resale value while the servers sit trapped.

## Why Does Bankruptcy Hurt AI Server Loans Worse Than Real Estate or Airplanes?
Two clocks run against the lender at the exact same time:
1. **No 60-day fast-track law:** Airplanes (`11 U.S.C. §1110`) keep their resale value for decades and have a 60-day legal return rule. AI servers lose resale value every quarter as faster chips ship, yet sit frozen under standard bankruptcy stays (`11 U.S.C. §362`).
2. **Every month frozen destroys cash value:** In the 2022–2023 computing-farm bankruptcies, equipment lenders waited **6 weeks to 13 months** just to reach a resolution.
3. **Physical teardown is slow and expensive:** Even after winning court permission to sell, a lender must give at least **10 days' legal notice**, match every serial number, wipe drives under **NIST SP 800-88 Rev. 2**, run **2.25 hours** of NVIDIA hardware diagnostics per 8-chip server, and screen buyers under May 2025 U.S. export-control rules.

## Why Does It Break in the Real World?
- **Double-pledging fraud:** Without strict serial-number checks tied to public ownership claims, borrowers can pledge the same machines twice (as alleged in the December 2025 SDNY Tricolor auto-loan indictment: **$2.2B** pledged against **$1.4B** of real vehicles).
- **Late warning signs get missed:** Trouble almost always shows up months before a missed loan payment: two consecutive late customer payments (Stability AI short-paid AWS one month before skipping), customer cash runway falling under **12 months**, contract edit requests, monthly profit converging on debt due (such as **$2M** vs. **$7M/month**), unpaid power bills (Compute North), or mismatched serial filings.

## Why Is It Hard to Fix? (The Hard Legal Delay Wall)
Once a borrower files for bankruptcy, federal court schedules control the clock. A **6-to-18-month** legal freeze layered on top of a fast-aging computer chip turns a conservative loan into a steep loan balance loss unless the machines stay powered and earning rent inside the room.

## Direct Fix & What Would Prove This Wrong
- **Direct fix:** Act on the seven early-warning signals *before* a missed payment. Keep the cluster earning in place via a pre-signed landlord access agreement, a pre-named backup operator (ready in **30 days**), a **12-month** customer-default reserve or insurance layer (modeled on container leasing, where insurers paid **$75.1M** after Hanjin's 2016 collapse), and strict serial-number matching.
- **What Would Prove This Wrong:** If U.S. bankruptcy courts routinely lifted stays on AI server clusters inside 30 days, or if used AI servers held 95%+ of their resale value across a 15-month freeze.

## Honest Evidence Boundaries
- Recovery figures, 15-month freeze math (−$9.41M on a $30M loan), 2.25-hour test times, and historical precedents come directly from the pinned local 2025–2026 sources listed above.
- Real-world default recovery on a large GPU cluster has not yet been tested in a public U.S. taking back servers auction as of late 2026.
