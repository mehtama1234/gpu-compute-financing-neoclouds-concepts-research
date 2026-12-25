# Wiring Cash on a Paper Quote Means Paying for Racks Before Anyone Checks a Single Serial Number

- **Verified Local Sources:** `raw-material/frontier-sources/amcompute-ddtl-covenants-lta-2026-12.md`, `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`, `raw-material/frontier-sources/amcompute-gpu-debt-pricing-2026-12.md`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## Start From Scratch (30-Second Plain Picture)
A $100M room of AI servers does not show up on one truck on Monday morning. Racks arrive in waves over months as power rooms and liquid cooling turn on. If a bank wires the entire loan on Day 1, the borrower pays millions in interest on idle cash — and if the vendor or power room slips, **$241.67M** can end up stranded with no working racks. Releasing money rack by rack only *after* an independent inspector checks serial numbers saves **$7.54M** in idle interest and stops cash from leaving before real machines are on site.

## Why Do Lenders Release Loan Cash in Stages Instead of One Lump Sum?
Staged draws match cash leaving the bank to physical machines arriving in the power room:
1. **Lower idle interest:** While waiting for racks to ship, borrowers pay only a small unused-line fee — for example, **0.20% rising to 0.40% after 6 months** on DigitalOcean's September 2026 **$725M** loan, and **0.25%–0.50%** across CoreWeave staged loans.
2. **Built-in refinancing pressure:** Short bridge loans raise the interest rate every 90 days if not replaced by long-term debt — such as Core Scientific's November 2026 **$1.1B** staged loan (base bank rate + **3.50%** with step-ups from day 90) and Nebius's October 2026 **$3.5B** bridge (base bank rate + **2.75%**, stepping up **0.25%** every 90 days to a **3.50%** cap).

## Why Does It Break in the Real World?
- **Wiring on paper quotes strands cash:** Over one-third of 110 data-center projects due in 2025 missed their power dates, and building-only engineers often skip server price checks (one reviewed quote priced GPU boards at **2.8 times** true market price). Wiring money on a pre-delivery quote sends cash out before verified servers exist.
- **Operating expenses eat hardware cash:** If loan cash is allowed to pay salaries, rent, or software, the lender holds debt with zero physical machines behind it. In American Compute's 1,024-chip B200 model (**$79M** hardware cost at **70%** debt), closing fees, storage, and operating reserves require **$27.8M** of owner cash at close plus roughly **$10M** in operating-loss buffer (about **$38M** total owner cash).

## Why Is It Hard to Fix? (The Hard Feedback and Delay Wall)
Once cash is wired to a vendor or borrower without physical serial verification, the lender cannot pull it back if power slips past the customer's **30-to-45-day** cancellation window.

## Direct Fix & What Would Prove This Wrong
- **Direct fix:** Enforce three hard release gates before every wire: (1) a written schedule linking chip delivery, power turn-on, and customer acceptance, (2) physical on-site serial-number matching to factory invoices and public ownership claims, and (3) a witnessed **24-to-72-hour** full-load heat and power burn-in test signed by an independent inspector. Pair this with a **3-month** cash payment reserve, minimum incoming cash of **$1.15–$1.25 per $1.00** of debt due, and quarterly used-hardware appraisals.
- **What Would Prove This Wrong:** If quote-funded AI loans with zero on-site serial checks or burn-in tests never suffered stranded cash when power rooms missed delivery dates.

## Honest Evidence Boundaries
- Specific reserve sizes (3 months), cash-coverage minimums ($1.15–$1.25 per $1.00 owed), and 24–72 hour burn-in norms reflect documented 2026 market standards from American Compute rather than a single universal law; individual credit agreements vary by borrower strength.
