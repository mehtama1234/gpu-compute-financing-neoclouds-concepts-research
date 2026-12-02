# Papers, SEC Filings & Empirical Findings Ledger

> **Scope & Provenance:** Every paper, rating-agency report, legal client alert, SEC filing, and empirical dataset below is pinned to verified local files in `raw-material/extracted/` and `raw-material/frontier-sources/`. Zero numbers or citations are invented.

---

## 1. Academic Papers, Rating Agencies & Legal Research

| Source | Date | Lens | Core Verified Empirical Findings | Pinned Local File |
|---|---|---|---|---|
| **arXiv:2611.20242** (*Markets for Compute and Inference: Structure, Financing, and Risk*) | Nov 15, 2026 | Academia | Audits Silicon Data, Ornn (`OCPI`), and GPU Rental Prices: **143 of 172 (83.1%)** overlapping Ornn daily values revised by up to **5.6%**; GPU Rental Prices restated history on Oct 26, 2026 (**122.96 -> 109.72, -10.77%**). Proves posted-price indices allow zero-cost rate-card manipulation while thin transaction indices can be moved via small loss-making trades; prescribes volume thresholds, participant share caps, multi-day windows, and explicit revision rules. | `raw-material/frontier-sources/arxiv-2611-20242-markets-for-compute-and-inference.md` |
| **Harvard Business School** (*Meta: Accounting for AI Data Center Depreciation*) | Early 2026 | Academia | Meta CapEx climbing from **$72.2B (2025)** to projected **$135B (2026)**; extended server/network useful life from **4.0 to 5.5 years**, cutting 2025 depreciation expense by **$2.9B**. Frames core tension between physical reliability and 2–3 yr economic obsolescence. | `raw-material/frontier-sources/hbs-meta-ai-datacenter-depreciation-2026.md` |
| **KBRA** (*AI Compute Financings: Evaluating Re-Leasing Risk for GPUs and TPUs*) & **Saturn Funding Trust** | Jun & Nov 2026 | Rating Agency | Defines re-leasing risk as *"whether customers would continue using the capacity at an attractive price,"* not physical functionality. Assigned preliminary **A-** to **$29.6B** Saturn Funding Trust notes ($27.2B sr / $2.4B sub) on 5-yr triple-net **UCC § 2A-407 hell-or-high-water** Vera Rubin NVL72 lease to SpaceX (Reuters: ~8.259% yield on largest tranche). | `raw-material/extracted/04-kbra-on-gpu-re-leasing-risk.txt` |
| **Houlihan Lokey** (*Digital Infrastructure Industry Update Q1 2026*) | Q1 2026 | Investment Bank | Documents **625 bps** spread compression from CoreWeave's 2023 Blackstone TacOpps facility (**SOFR + 850 bps**) to its March 2026 MUFG-led **$8.5B** A-rated GPU facility (**SOFR + 225 bps**); tracks ~$15B Q1 2026 HoldCo/ABS digital infra issuance. | `raw-material/frontier-sources/houlihan-lokey-digital-infra-q1-2026.md` |
| **Quinn Emanuel** (*Emerging Litigation Risks in Financing AI Data Centers Boom*) | Mar 13, 2026 | Legal | Identifies key 2026 litigation vectors: CoreWeave's May 2024 $7.5B (~11% variable) facility began repayments in Jan 2026 as collateral values fell; missed delivery dates triggering offtake termination; Chapter 11 adequate protection vs. delay; colocation priority disputes. | `raw-material/frontier-sources/quinn-emanuel-ai-datacenter-litigation-2026.md` |
| **State of AI Report Compute Index** (*GPU Lifetime and Economics*) | Oct 31, 2026 | Industrial Lab Benchmark | Tracks hyperscaler/neocloud depreciation extensions (CoreWeave 6-yr useful life) vs. physical failure rates and inference-tier migration. | `raw-material/frontier-sources/state-of-ai-gpu-lifetime-2026.md` |
| **ModulEdge** (*How the GPU Cloud Business Works*) | Jun–Nov 2026 | Industry Production | Documents H100 rental compression (**>$8/hr in 2023 -> $2.85–$3.50/hr in early 2026, -64% to -75%**), **~70% utilization breakeven**, and **-$330k/mo vs +$340k/mo** swing on a 1,024-GPU cluster (55% vs 85% util). | `raw-material/frontier-sources/moduledge-neocloud-unit-economics-2026.md` |
| **New Market Pitch** (*How Much Debt Is Funding the AI Boom?*) | Nov 1, 2026 | Industry Macro | CoreWeave Q2 2026 revenue **$2.58B**, net loss **-$626M** on **$640M net interest**; ~$104B backlog; tracked CoreWeave corporate bonds at **14.04% median yield** (+9.3% over UST) on Oct 29, 2026; IMF circular-deal warning & Moody's Oct 2026 warning of **2027–2029 private-credit refinancing wave**. | `raw-material/frontier-sources/newmarketpitch-ai-infrastructure-debt-boom-2026.md` |

---

## 2. Primary Industry Datasets & Crash-Course Dossiers (`amcompute.com`)

| Dataset / Dossier | Scale / Empirical Sample | Core Verified Findings | Pinned Local File |
|---|---|---|---|
| **GPU Residual Value Report 2026** | **76,775** arm's-length secondary transactions covering **622,098 units** across **679 components** (since 2023) | Replaces curve-fitting with **3 residual bands**; ranks 5 adverse events (NVIDIA margin compression 75%->65% = `-29%` residuals; Cast AI 5% enterprise GPU utilization; bullwhip phantom ordering; hyperscaler refresh; tech obsolescence); documents 40 kW -> 120 kW -> 600 kW rack power wall; **Dell +18%** resale premium; 8 modeling traps. | `raw-material/extracted/05-gpu-residual-value-report-2026.txt` |
| **State of the Neoclouds 2026** | **536** non-hyperscaler GPU operators in **45 countries** | **399 GPU-native** (53% `<=50` employees); **10 operators hold 87%** of disclosed equity ($16B); **174 mid-market operators** sit in the debt gap; **91 sovereign AI clouds** (NVIDIA sovereign >$30B); **$192B across 28 miner-to-AI leases**; Ornn `OCPI-B200` $2.31 -> $8.14 -> $7.46; Rack Report index at **75** (Aug 2026, -22.1% YoY). | `raw-material/extracted/17-state-of-the-neoclouds-2026.txt` |
| **GPU Loan Default Recovery Casebook (1979–2026)** | **29** hardware-credit stress cases (1979 IBM, 2022–2024 mining bust, 2023–2026 GPU stress) | Mining lenders who took machines back/cash recovered **37%–65%** (Bitfarms/BlockFi 37%, Stronghold/NYDIG `<59%`, Core/NYDIG 65%); lenders who kept machines earning recovered **80%–100%** (Argo 100%, Core Scientific notes 80%, Greenidge in-kind). Benchmark: Moody's bank loans **80.7%**, 2001 telecom bonds **16–16.5¢**. | `raw-material/extracted/08-what-lenders-recover-when-gpu-loans-default.txt` |
| **Neocloud Unit Economics** | **2,326** pricing observations across 8 providers & 10 GPU SKUs; CoreWeave FY25 10-K | CoreWeave FY25: **$5,131M rev**, **$3,093M Adj. EBITDA (60.3%)**, -$2,454M D&A, -$46M op. loss, -$1,229M interest on **$21.4B debt**, **-$1,167M net loss**; Microsoft = **67%** of 2025 rev (62% in 2024); AWS cut P5 H100 on-demand up to **45%** (Jun 2025). | `raw-material/extracted/16-the-neocloud-business-model.txt` |
| **Best OEMs for AI Servers (2026)** | Top 6 OEMs + Taiwanese ODMs | Dell **$43.6B**, Supermicro **$21.3B** (2–4 wk lead time, but 2020 SEC $17.5M fine, Oct 2024 EY resignation, **Mar 2026 DOJ $2.5B China smuggling indictment**), HPE **$17.8B**, Lenovo **$14.5B**, Gigabyte **~$7.3B**. | `raw-material/extracted/30-best-oems-for-gpu-servers.txt` |
| **Ampere to Blackwell + Rubin Specs** | 7 generations (V100 -> R200) | Full dense TFLOPS (BF16/FP8/FP4), HBM2–HBM4 (22 TB/s), NVLink 2–6 (3.6 TB/s), TDP (300 W -> 1,400 W -> 600 kW/rack). | `raw-material/extracted/29-nvidia-gpus-ampere-to-blackwell.txt` |

---

## 3. Primary SEC Filings & Legal Precedents Cited Across the Repo

| Entity / Filing | Key Contractual or Financial Fact Verified |
|---|---|
| **CoreWeave S-1 / Q4 2025 10-K / Form 8-K (Ex. 10.23, 10.24)** | Microsoft $10B (7-yr, 120-day stale-invoice waiver, hardware-specific SLA); OpenAI $11.9B (5-yr, $350M IPO stock, Sec. 10(c) 2-business-day insolvency assignment); NVIDIA $6.3B unsold-capacity order through Apr 13, 2032. |
| **NVIDIA Form 10-Q (Jul 26, 2026) & Form 8-K (Aug 17, 2026)** | $36B unsold-capacity commitments; $3.5B AI cloud lease guarantees; **$105B** SB Energy / PORTS Technology Campus lease guaranty (4.25 GW Ohio, OpenAI affiliate)—zero signed used-GPU resale floors. |
| **IREN / Microsoft Form 8-K (2025) & IREN FY25 10-K** | $9.7B 5-yr GB300 deal w/ **20% tranche prepayment** (credited after mo 24); BC Court of Appeal **2024 BCCA 244** upheld SPV limited-recourse ring-fence against NYDIG ($20M settlement Aug 2025). |
| **SharonAI / ESDS Form 10-Q Ex. 10.17 (May 2026)** | $1.25B 5-yr MSA (8,200 B300s), **$140M LC/bank guarantee**, 36-mo no termination for convenience. |
| **HPE / Soluna SEC Ex. 10.105 (2024)** | $34.3M 36-mo deal requiring **$10.29M (30%) upfront deposit**; 6 consecutive months SLA breach = MAC termination + refund. |
| **U.S. Bankruptcy Code & UCC** | **11 U.S.C. § 362** (automatic stay), **§ 361** (*Timbers*, 484 U.S. 365: decline not delay), **§ 1110** (60-day aircraft rule—absent for GPUs), **§ 365** (executory contract rejection), **UCC § 2A-407** (hell-or-high-water), **UCC §§ 9-610 / 9-612** (10-day commercial sale notice). |
