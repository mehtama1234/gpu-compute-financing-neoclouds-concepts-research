# Primary Source Extract: American Compute — GPU Loan Syndication and Participations

- **Source URL:** `https://www.amcompute.com/gpu-loan-syndication`
- **Publisher:** American Compute, Inc.
- **Inspected Date:** 2026-12-08
- **Inspection Scope:** `complete_source_read`

## 1. Market Summary (88 Public GPU Financings Naming Lenders)

| Named Lenders | Deals | Headline Amount |
|---|---:|---:|
| One named lender | 49 | $52B |
| 2–4 named lenders | 19 | $223B |
| 5–9 named lenders | 16 | $88B |
| 10 or more | 4 | $4.79B |

- Below $250M, 12 of 14 deals had a single lender; above $1B, 26 of 43 had two or more.
- Allocations by individual lender are not public.

## 2. How a GPU Loan Is Syndicated
- **Leads sell down to participants:** Borrower mandates one or more lead arrangers who structure the loan, commit to a share, and syndicate the remainder. An administrative agent passes payments; a collateral agent holds liens on the GPUs, customer contract, and controlled collection account for all lenders.
- **Everyone lends to one SPV:** Borrower is typically an SPV owning servers and signing the offtake contract. Lenders share one security package and vote on waivers by majority; participants trade control for smaller ticket sizes.
- **Syndication vs. Participation:** In a syndication, every lender signs the credit agreement and is a lender of record. In a participation, the lender of record sells an interest in its share; the participant has a contract only with that lender, not with the borrower, and votes through the selling lender if at all.
- **Club deal:** Small group (2–4 lenders) negotiating and funding together with no arranger syndicating down; most private credit GPU deals start as clubs.

## 3. Who Leads and Who Participates (73 Named Lenders)

| Lender Type | Lead Seats | Participant Seats |
|---|---:|---:|
| Bank | 105 | 70 |
| Private credit | 19 | 8 |
| Asset manager | 11 | 11 |
| Hedge fund | 4 | 4 |
| GPU-native lender | 4 | 0 |
| Pension or insurer | 0 | 4 |
| Vendor finance | 1 | 0 |
| Shareholder | 1 | 0 |
| Export credit | 0 | 1 |

- 32 of 73 named lenders have only ever participated (e.g., Credit Agricole joined 8 GPU syndicates). Insurers and pensions appear only as participants (e.g., Crusoe $225M led by Upper90).
- Oversubscription signals: Lambda $926M drew >$5B of orders (Octus); GMI Cloud $445M Taiwan loan brought in 14 banks (~2.5x covered, UDN).

## 4. Selected 5+-Lender Syndicates (2023–Sep 2026)
- **DigitalOcean (Sep 2026, $725M):** Lead MUFG; Participants Axos, BMO, Wells Fargo, PNC. Fixed per advance at term SOFR swap + 2.75%; commitment fee 0.20% rising to 0.40% after 6 months.
- **Zankore (Sep 2026, $3.1B):** Leads Citi, ING, Natixis, Qatar National Bank, UOB.
- **Nscale (Aug 2026, $1.85B):** Leads JPMorgan, Goldman Sachs; Participants Credit Agricole, Deutsche Bank, Mizuho, SMBC, RBC, Citizens Bank. Floating 3M Term SOFR + 2.375%; fixed SOFR swap + 2.375%.
- **Lambda (Aug 2026, $926M):** Leads Morgan Stanley, MUFG; Participants Citizens Bank, Credit Agricole, Wells Fargo. SOFR + 3.00%, OID 99.5.
- **Nebius (Jul 2026, $775M):** Leads MUFG, ABN AMRO, Bank of America, Deutsche Bank, HSBC; Participants Citi, Credit Agricole, ING, Morgan Stanley, Goldman Sachs. 1M Term SOFR (0% floor) + 2.50%.
- **CoreWeave (Mar 2026, $8.5B):** Leads MUFG, Morgan Stanley, Goldman Sachs, JPMorgan, Blackstone. Floating daily SOFR + 2.25%; fixed UST + 2.00% (~5.9%); 0.50% undrawn fee.
- **Nscale (Feb 2026, $1.4B):** Leads Goldman Sachs, Blue Owl; Participants Pimco, LuminArx, Stonepeak, Neuberger Berman, ABN AMRO. Term SOFR + 5.00% (possible 0.25% step-up).
- **Vantage Data Centers / Stargate (Nov 2025, $38B):** Leads JPMorgan, MUFG; Participants Wells Fargo, BNP Paribas, Goldman Sachs, SMBC, Societe Generale. ~SOFR + 2.5% (reported).
- **CoreWeave (Jul 2025, $2.6B):** Leads Morgan Stanley, MUFG, Goldman Sachs; 7 bank participants. SOFR + 4.00%; 0.50% undrawn fee.
- **CoreWeave (May 2024, $7.5B):** Leads Blackstone, Magnetar; 8 fund/asset-manager participants. Term SOFR + 6.00%–6.50% (IG contracts) vs. SOFR + 13.00% (non-IG).
- **CoreWeave (Aug 2023, $2.3B):** Leads Magnetar, Blackstone; 5 fund participants. Term SOFR + 9.6196%.

## 5. Six-Item Participant Checklist
1. **Information:** Same data room the lead saw (customer contract, hardware list/invoices, site & power docs, financial model, monthly post-close reporting).
2. **Appraisal:** Current and maturity equipment value.
3. **Security:** First lien on servers, assignment of customer contract, controlled collection account held by collateral agent for all lenders.
4. **Insurance:** Property cover naming lenders; compute default protection and residual value insurance where bought.
5. **Backup operator:** Named party to keep the cluster running if the borrower fails.
6. **Votes:** Which decisions require unanimous consent vs. majority; in a participation, voting runs through the selling lender if at all.
