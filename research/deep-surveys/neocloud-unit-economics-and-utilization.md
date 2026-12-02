# Neocloud Business Models, Utilization Breakeven, and Own-vs-Rent TCO

## Provenance & Pinned Local Sources
- `raw-material/extracted/16-the-neocloud-business-model.txt` (American Compute, The Neocloud Business Model)
- `raw-material/extracted/17-state-of-the-neoclouds-2026.txt` (American Compute, State of the Neoclouds 2026)
- `raw-material/extracted/27-owning-vs-renting-gpu-clusters.txt` (American Compute, Owning vs Renting GPU Clusters)
- `raw-material/extracted/28-who-is-building-compute-and-why.txt` (American Compute, Who Is Building Compute and Why)
- `raw-material/frontier-sources/moduledge-neocloud-unit-economics-2026.md` (ModulEdge, How the GPU Cloud Business Works, 2026)
- `raw-material/frontier-sources/newmarketpitch-ai-infrastructure-debt-boom-2026.md` (New Market Pitch, Nov 2026)

---

## 1. First-Principles Mechanism: Perishable Compute Hours Meet Fixed Debt Service
A neocloud is a pure-play GPU cloud provider that buys accelerators, hosts them in colocation facilities, and sells GPU-hours for AI training and inference. The category generated over **$25 billion** in 2025 revenue (`moduledge-neocloud-unit-economics-2026.md`).

The core physical and financial constraint is **perishability**: an unrented GPU-hour at 2:00 AM cannot be stored in a warehouse and sold next Tuesday. Meanwhile, the cost stack—debt principal and interest, colocation power commitments, staff, and insurance—is almost entirely **fixed** per month.

## 2. Two Competing Commercial Models
Pinned deal data (`16-the-neocloud-business-model.txt`) highlights the stark divide between contracted vs spot neoclouds:
- **Take-or-Pay Contracted Model (e.g., CoreWeave):** Customers commit to fixed GPU-hours for 2–5 years and pay whether they use the cluster or not. CoreWeave reached **$66.8B** in contracted backlog at end-2025 (~13x annual revenue), rising to ~$104B by June 2026 (`newmarketpitch-ai-infrastructure-debt-boom-2026.md`). At CoreWeave's published $6.16/hr rate and 100% utilization, an 8-GPU H100 SXM server grosses **$432,000/year**.
- **Market-Priced / On-Demand Model (e.g., Lambda):** Prices float with spot supply and demand. Lambda raised H100 SXM pricing from $2.59 to $3.49/hr in Jan 2024 (+35%), cut back to $2.99 by Aug 2024, and sat at $3.44/hr in Feb 2026 ($241,000/year per 8-GPU node at 100% utilization).

## 3. The ~70% Utilization Cliff & Interest Coverage Trap
Because fixed costs do not shrink when GPUs sit idle, leveraged neoclouds exhibit extreme operating leverage:
- **Utilization Breakeven:** A debt-financed cluster breaks even around **70% utilization** (`moduledge-neocloud-unit-economics-2026.md`). On a 1,024-GPU H100 cluster, moving from **55% to 85% utilization** flips monthly net cash flow from **-$330,000/month** to **+$340,000/month**—a $670,000/month swing on the exact same hardware.
- **EBITDA vs Net Income Divergence:** CoreWeave carried **$21.4B** in debt at end-2025 and paid **$1.2B** in 2025 interest against a 60% adjusted EBITDA margin (`16-the-neocloud-business-model.txt`). In Q2 2026, CoreWeave doubled revenue to **$2.58B** yet still posted a **$626M net loss** driven by **$640M of net interest** (`newmarketpitch-ai-infrastructure-debt-boom-2026.md`).

## 4. Enterprise Own vs Rent vs Hybrid TCO
For an enterprise deploying **256 NVIDIA B200 GPUs** (32 air-cooled servers, colocated in Texas, 3-year horizon; `27-owning-vs-renting-gpu-clusters.txt`):
- Hardware costs ~$20M, typically financed at ~70% LTV (~$6.3M upfront equity).
- 3-year TCO with debt, power, colo, staff, and setup is **$28.0M** assuming 15% ($2.957M) residual value, or **$31.0M** at 0% residual value.
- Owning beats renting **only** when the enterprise maintains high, steady utilization across the full 3-year horizon; bursty or uncertain workloads favor a **hybrid** split (e.g., owning 128 GPUs for baseline load and renting 128 on-demand for peaks).

## 5. Fundamental Limit
**`waiting_or_movement`**: Compute capacity is strictly perishable—idle waiting time destroys revenue permanently while fixed power, colocation, and debt-service meters never pause, making sustained utilization above the ~70% breakeven threshold the dividing line between compounding equity and rapid insolvency.
