# Lender Pilot and Recovery Tabletop

Use this pack to evaluate whether ComputeCredit OS improves a real GPU credit decision and whether the lender and its partners can execute a documented recovery. Complete one copy per institution. Do not enter borrower information or transaction evidence unless the institution has authorized its use and the storage location is approved.

## Pilot agreement

| Field | Entry |
|---|---|
| Institution and business unit | |
| Pilot sponsor and credit owner | |
| Analyst and independent reviewer | |
| Data and security contact | |
| Pilot start and end dates | |
| Approved facilities and records | |
| Permitted use, retention, deletion, and sharing | |
| Existing servicing and document systems | |
| Decision deadline and escalation contact | |

Before receiving records, agree the approved transfer path, access list, retention period, deletion procedure, and whether results can be cited outside the pilot. Use synthetic or redacted records until that agreement is in place.

## Historical replay set

Select three completed decisions from the same lender workflow: a clean draw, a delayed deployment, and a waiver. Include cases with missing or conflicting evidence when available. Freeze the source packet to what was available on the original decision date.

| Replay | Facility reference | Decision date | Decision type | Source packet frozen | Missing or conflicting evidence noted |
|---|---|---|---|---|---|
| Clean draw | | | | | |
| Delayed deployment | | | | | |
| Waiver | | | | | |

For each replay, record the ordinary-process decision before the independent review. The independent reviewer should not see the original recommendation until submitting their own calls.

## Decision and reproducibility record

| Replay | Rack | Requested cents | Governing order and clause | Evidence available by decision date | Call: FUND, HOLD, or other | Exposure cents | Required next action | Reviewer result |
|---|---|---:|---|---|---|---:|---|---|
| | | | | | | | | |

A replay is reproducible only when the second reviewer reaches the same rack-level calls, dollar exposure, and required action from the dated evidence packet. Record citation gaps separately from a changed credit call or amount.

The prototype API supports a blinded draw replay: start the reviewer session, issue the `replay-packet` for the frozen draw, then record their calls through `independent-review`. In a production workspace, it keeps original calls hidden from non-preparers and saves a comparison tied to the original packet hash. It records the first server session time and, when an operator supplies an institution-recorded deadline, whether submission preceded it; the deadline remains unverified by the application. Local demo access remains open for seeded walkthroughs. Use the packet's source classification to keep synthetic fixtures separate from unverified claims. The API does not record ordinary-process baseline or whole-process analyst time; enter those from the institution's approved records below. Do not count this capability as a completed partner replay.

## Pilot measures

Record baseline and pilot values using the same start and end points. Include every material review in scope, including incomplete files and holds.

| Measure | Baseline | Pilot | Definition and source |
|---|---:|---:|---|
| Material reviews in denominator | | | All in-scope draw and waiver reviews |
| Reviews independently reproduced before deadline | | | Matching rack calls, exposure, and next action |
| Reproducibility rate | | | Reproduced reviews divided by all reviews |
| Elapsed review time | | | Receipt of complete or incomplete packet to recorded decision |
| Analyst hours | | | Time spent collecting evidence, reconciling, and preparing review |
| False holds | | | Holds later determined unsupported by evidence available at decision time |
| Missed exceptions | | | Material exception not identified before the decision |
| Funding-condition changes | | | Conditions added, removed, or amended during review |
| Borrower evidence burden | | | Requests, resubmissions, and elapsed time to provide evidence |
| Reviewer citation gaps | | | Decision claims without a traceable source passage |

Record the source for each measure and identify who calculated it. Do not combine simulated values with observed customer results.

## Live shadow review

| Field | Entry |
|---|---|
| Facility reference and decision deadline | |
| Decision owner | |
| Independent reviewer | |
| Frozen evidence timestamp | |
| Ordinary process recommendation and time | |
| ComputeCredit OS recommendation and time | |
| Independent reviewer recommendation and time | |
| Rack-level differences and resolution | |
| Final lender decision | |
| Evidence or integration friction | |

The lender retains the credit decision and all required approvals. Record whether the system changed the decision, the evidence request, the exposure calculation, or only the time and documentation.

## Repeat-use decision

| Question | Answer and evidence |
|---|---|
| Will the team use this on another facility? | |
| Who approves the next use and budget? | |
| What workflow must integrate first? | |
| What data or security issue remains open? | |
| What result would justify payment or expanded scope? | |
| Decision date and accountable owner | |

## Recovery tabletop

Run this with the lender, colocation representative, collateral agent, backup operator, counsel, and insurer when relevant. Use a fictional or explicitly authorized case. The tabletop tests decisions, authority, evidence, and handoffs. It does not establish that a real site can be accessed or assets can be sold.

| Exercise role | Participant | Authority and contact path |
|---|---|---|
| Lender incident lead | | |
| Colocation site representative | | |
| Collateral agent | | |
| Backup operator | | |
| Counsel | | |
| Insurer or claims contact | | |
| Recorder | | |

### Scenario timeline

| Time or event | Decision and accountable role | Evidence required | Actual elapsed time | Blocker or unresolved dependency |
|---|---|---|---:|---|
| Event detected and authenticated | | | | |
| Facility exposure and affected serials reconciled | | | | |
| Site access and power continuity confirmed | | | | |
| Contractual notices and cure steps authorized | | | | |
| Escrow custody and operator access approved | | | | |
| Backup operator accepts or declines takeover | | | | |
| Insurance and buyer-screening requirements confirmed | | | | |
| Collateral appraisal or disposition authorized | | | | |
| Sale proceeds, fees, and net recovery evidenced | | | | |
| Cash posting and facility balances reconciled | | | | |
| Trustee or investor reporting completed | | | | |

### Tabletop findings

| Finding | Severity | Owner | Due date | Evidence of closure |
|---|---|---|---|---|
| | | | | |

Record the first dependency that prevents the next lawful and operational step. Assign an owner and due date. Close the tabletop with the participants' agreement on escalation contacts, evidence sources, and what cannot yet be demonstrated.

## Sharing and outcome permissions

Complete this section before retaining or reusing any real recovery or sale observation.

| Data item | Owner | Permission to retain | Permission to anonymize | Permission to use in research or index | Expiry or revocation terms |
|---|---|---|---|---|---|
| Facility and serial linkage | | | | | |
| Sale date, SKU, and quantity | | | | | |
| Gross proceeds, fees, and net proceeds | | | | | |
| Buyer identity and independence evidence | | | | | |
| Appraisal and sale documents | | | | | |

No observation enters a shared index until the required permission, provenance, counterparty independence, and privacy review are documented.
