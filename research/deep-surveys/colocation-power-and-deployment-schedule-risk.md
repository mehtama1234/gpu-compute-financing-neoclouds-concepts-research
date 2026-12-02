# Colocation Contracts, Power Delivery, and Deployment Schedule Risk

## Provenance & Pinned Local Sources
- `raw-material/extracted/02-where-gpu-deals-break-our-diligence-deck.txt` (American Compute, Where GPU Deals Break)
- `raw-material/extracted/10-gpu-deployment-and-schedule-risk.txt` (American Compute, GPU Deployment and Schedule Risk)
- `raw-material/extracted/13-gpu-finance-glossary.txt` (American Compute, GPU Finance Glossary)
- `raw-material/extracted/25-how-to-read-colocation-contracts.txt` (American Compute, How to Read Colocation Contracts for GPU Clusters)
- `raw-material/frontier-sources/quinn-emanuel-ai-datacenter-litigation-2026.md` (Quinn Emanuel Client Alert, Mar 2026)

---

## 1. First-Principles Mechanism: A Colocation MSA Is a License, Not a Lease
Financial models often treat data-center colocation as a stable, utility-like real-estate lease. Review of private U.S. colocation Master Service Agreements (MSAs) proves the opposite (`25-how-to-read-colocation-contracts.txt`):
- **Explicit Disclaimer of Tenancy:** Colocation contracts explicitly disclaim any landlord-tenant relationship and declare themselves services licenses, not leases of real property.
- **Unilateral Provider Rights:** Because the operator is a **licensee** rather than a tenant, the facility provider can enter the cage at any time for maintenance or any reason, and can relocate the operator's racks on **five days' notice—or none at all**—without tenant eviction protections.
- **Service Order Form Granularity:** The attached Service Order Form locks in cabinet/cage counts, power commitment in kW per rack, and bandwidth in Mbps—meaning an operator cannot unilaterally upgrade from air-cooled Hopper racks to high-density liquid-cooled Blackwell racks without renegotiating power and cooling infrastructure.

## 2. Serial Critical-Path Schedule Risk
Deploying a financed GPU cluster is a **serial critical path** (`10-gpu-deployment-and-schedule-risk.txt`, `02-where-gpu-deals-break-our-diligence-deck.txt`):
1. Utility substation & transformer energization
2. Facility power & liquid-cooling fit-out
3. OEM server manufacturing & InfiniBand delivery
4. Rack-and-stack, optical cabling, and cluster burn-in testing
5. Offtaker acceptance testing & billing start date (RFS — Ready for Service)

Because these five stages execute sequentially, a 60-day slip in utility switchgear or liquid-cooling manifolds delays the entire revenue start date by 60 days while **interest on drawn construction/equipment debt accrues immediately**.

## 3. Where Deals Break: Delivery-Date Termination & Tri-Party Access
`quinn-emanuel-ai-datacenter-litigation-2026.md` highlights that missed delivery dates are a primary litigation trigger in AI data-center financing:
- If deployment slips past the offtake contract's outside delivery date and cure period, the customer can terminate penalty-free or claim liquidated damages—leaving the SPV holding energized hardware with zero contracted revenue.
- Without a **tri-party lender access / step-in agreement** signed by the colocation provider, a borrower default on colocation bills lets the facility suspend power or assert warehouseman/contractual liens over the lender's GPUs.

## 4. Fundamental Limit
**`waiting_or_movement`**: Physical power delivery, cooling retrofits, and serial commissioning impose rigid waiting times before a cluster can earn its first dollar; every week of schedule slip burns non-recoverable interest and narrows the buffer before offtaker cancellation cutoffs trigger.
