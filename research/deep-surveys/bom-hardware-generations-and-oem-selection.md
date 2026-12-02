# Reading the BOM, Ampere-to-Blackwell Economics, and OEM/ODM Supply Chains

## Provenance & Pinned Local Sources
- `raw-material/extracted/09-how-to-read-the-bom.txt` (American Compute, How to Read the BOM)
- `raw-material/extracted/29-nvidia-gpus-ampere-to-blackwell.txt` (American Compute, NVIDIA AI GPU Differences from Ampere to Blackwell)
- `raw-material/extracted/30-best-oems-for-gpu-servers.txt` (American Compute, Best OEMs for AI GPU Servers: Tier List 2026)
- `raw-material/frontier-sources/state-of-ai-gpu-lifetime-2026.md` (State of AI Report Compute Index, Oct 2026)

---

## 1. First-Principles Mechanism: Why "GPU Count" Is a Broken Unit of Collateral
Credit memos routinely summarize collateral as "1,024 H100s" or "256 B200s." Yet two clusters with identical GPU counts can differ by 15–30% in upfront purchase price and over 40% in secondary-market liquidity (`09-how-to-read-the-bom.txt`, `30-best-oems-for-gpu-servers.txt`).

An 8x H100 server node runs **$200,000–$300,000** bare-bones (and up to **$400,000** fully configured with InfiniBand NICs, optical transceivers, switches, and NVMe storage; `18-private-credit-and-abs-for-gpus.txt`, `30-best-oems-for-gpu-servers.txt`). A 10% Bill of Materials (BOM) overcharge on a 64-node cluster immediately destroys millions of dollars of day-one lender equity cushion.

## 2. Ampere -> Hopper -> Blackwell: Architecture Boundaries Beyond TFLOPS
Across four generations since 2017 (Volta, Ampere, Hopper, Blackwell; `29-nvidia-gpus-ampere-to-blackwell.txt`), real-world MLPerf throughput is governed not by raw headline TFLOPS, but by three physical boundaries:
1. **HBM Capacity & Bandwidth:** Dictates maximum model size per node and token-generation speed during memory-bound inference.
2. **Interconnect Topology (NVLink / InfiniBand):** Determines whether multi-node training scales cleanly or stalls waiting on all-reduce communication.
3. **Thermal & Cooling Envelope:** Moving from air-cooled 8-GPU HGX nodes to rack-scale liquid-cooled Blackwell NVL72 systems forces a hard facility-compatibility split—limiting which secondary buyers can even host the used hardware.

## 3. OEM vs ODM Supply Chain & Secondary Liquidity
Hyperscalers (AWS, Google, Meta, Microsoft, Oracle) buy custom racks directly from Taiwanese ODMs, whereas neoclouds and enterprises buy from Tier-1 OEMs (`30-best-oems-for-gpu-servers.txt`):
- Estimated 2025 server revenue (including storage and networking): **Dell ($43.6B)**, **Supermicro ($21.3B)**, **HPE ($17.8B)**, **Lenovo ($14.5B)**.
- **Underwriting Tradeoff:** Faster-shipping OEMs may shorten time-to-revenue, while Tier-1 OEMs with globally transferable warranties, standardized chassis, and enterprise field-service networks command higher secondary-market resale prices and faster liquidation upon default.

## 4. Fundamental Limit
**`boundary_constraint`**: Memory bandwidth, interconnect fabric, rack thermal envelopes, and OEM warranty transferability impose hard physical and compatibility boundaries on both real-world cluster throughput and the pool of secondary buyers capable of purchasing used collateral.
