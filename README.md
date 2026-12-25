# How AI Computer Loans Actually Work (2023–2026) — Research, Whitepapers & ComputeCredit OS

A complete, evidence-pinned **Signal-Desk OS** research repository synthesizing the 30-resource GPU financing & neocloud crash course (`amcompute.com` + KBRA + SEC filings) alongside an 8-source external **State-of-the-Field Frontier Scan** (arXiv:2611.20242, Houlihan Lokey Q1 2026, Quinn Emanuel, Harvard Business School, State of AI Report, Peony, ModulEdge, New Market Pitch).

- **Google Drive NotebookLM Folder (24 native Google Docs + prompts):** [Signal-Desk-NotebookLM / gpu-compute-financing-neoclouds-concepts-research](https://drive.google.com/drive/folders/1_EO13ZR3SVPYB-zSbZWZGYsKdkHiCwi5)
- **Papers & Empirical Findings Hub:** [`PAPERS-AND-FILINGS-LEDGER.md`](research/papers-and-findings/PAPERS-AND-FILINGS-LEDGER.md) · [`THEME-SUBTHEME-TAXONOMY.md`](research/papers-and-findings/THEME-SUBTHEME-TAXONOMY.md)
- **Platform North Star Suite (`ComputeCredit OS`):** [`END-TO-END-COMPUTECREDIT-CHARTER.md`](platform-north-star/END-TO-END-COMPUTECREDIT-CHARTER.md) · [`NORTH-STAR-VISION.md`](platform-north-star/NORTH-STAR-VISION.md) · [`PRODUCT-SUITE-ARCHITECTURE.md`](platform-north-star/PRODUCT-SUITE-ARCHITECTURE.md) · [`FULL-STACK-SYSTEM-DESIGN.md`](platform-north-star/FULL-STACK-SYSTEM-DESIGN.md) · [`CODEX-HANDOFF-SPEC.md`](platform-north-star/CODEX-HANDOFF-SPEC.md) · [`BUILD-ROADMAP-AND-MOATS.md`](platform-north-star/BUILD-ROADMAP-AND-MOATS.md) · [`LENDER-PILOT-AND-RECOVERY-TABLETOP.md`](platform-north-star/LENDER-PILOT-AND-RECOVERY-TABLETOP.md) · [`SYNTHETIC-RECOVERY-TABLETOP-REHEARSAL.md`](platform-north-star/SYNTHETIC-RECOVERY-TABLETOP-REHEARSAL.md) · [`site/north-star.html`](site/north-star.html)
- **Active Learning Workbench:** [`site/learn.html`](site/learn.html)
- **Unified 3-Lens Survey:** [`analysis/survey/themes-and-3-lens-survey.md`](analysis/survey/themes-and-3-lens-survey.md)
- **Automated Weekly Engine:** Wired to `mehtama1234/frontier-signal-atlas/.github/workflows/reusable-signal-desk.yml@main` via `.github/workflows/signal-desk.yml`.

---

## Six Real-World Walls Behind $9M–$44M Cash Losses (and Verified Numbers)

The lab figures below are deterministic outputs from stated illustrative assumptions. They are not observed loan terms, customer savings, realized recovery rates, current market prices, or forecasts. Source-backed historical facts are described in the linked research briefs and retain their own scope and limitations.

| # | Theme Slug | Fundamental Limit | MML Brief (Schema-validated draft) | Zero-GPU Lab (scenario output) |
|---|---|---|---|---|
| 1 | `spv-debt-stack-and-offtake-underwriting` | `incentive_or_proxy_gap` | [Brief](mml/spv-debt-stack-and-offtake-underwriting.md) | [`lab01_spv_debt_stack.py`](labs/lab01_spv_debt_stack.py) — 6.25 percentage points spread compression; cash coming in vs. debt due drops `1.29x -> 0.58x` on cancellation |
| 2 | `gpu-depreciation-and-residual-value-risk` | `boundary_constraint` | [Brief](mml/gpu-depreciation-and-residual-value-risk.md) | [`lab02_gpu_depreciation_ltv.py`](labs/lab02_gpu_depreciation_ltv.py) — 70% loan share of hardware value climbs to `93.5%` mid-life loan share of hardware value ($1.99M book vs market gap) |
| 3 | `neocloud-unit-economics-and-utilization` | `waiting_or_movement` | [Brief](mml/neocloud-unit-economics-and-utilization.md) | [`lab03_neocloud_utilization_cliff.py`](labs/lab03_neocloud_utilization_cliff.py) — `69.79%` breakeven; 55% vs 85% swings monthly cash by `$672,768` |
| 4 | `default-recovery-and-bankruptcy-stay` | `feedback_or_delay` | [Brief](mml/default-recovery-and-bankruptcy-stay.md) | [`lab04_bankruptcy_stay_recovery.py`](labs/lab04_bankruptcy_stay_recovery.py) — 15-mo stay cuts recovery `88.0% -> 56.6%` (`+$9.41M` extra loss) |
| 5 | `colocation-power-and-deployment-schedule-risk` | `waiting_or_movement` | [Brief](mml/colocation-power-and-deployment-schedule-risk.md) | [`lab05_colocation_schedule_delay.py`](labs/lab05_colocation_schedule_delay.py) — 45-day substation slip breaches 150-day cutoff (`+$1.57M` burn) |
| 6 | `nvidia-backstops-and-circular-financing` | `incentive_or_proxy_gap` | [Brief](mml/nvidia-backstops-and-circular-financing.md) | [`lab06_vendor_backstop_vs_rvi.py`](labs/lab06_vendor_backstop_vs_rvi.py) — fire-and-storm & vendor backstops pay `$0` on resale crash; resale-price insurance cuts loss `$1.2M -> $0.05M` |
| 7 | `bom-hardware-generations-and-oem-selection` | `boundary_constraint` | [Brief](mml/bom-hardware-generations-and-oem-selection.md) | [`lab07_bom_oem_haircut.py`](labs/lab07_bom_oem_haircut.py) — 12.5% parts bill inflation lifts day-1 loan share of hardware value `70.0% -> 78.7%`; OEM resale edge `$3.05M` |
| 8 | `compute-price-indices-and-market-risk` | `information` | [Brief](mml/compute-price-indices-and-market-risk.md) | [`lab08_compute_index_manipulation.py`](labs/lab08_compute_index_manipulation.py) — `$480` trade lifts uncapped thin index `5.71%` vs `2.0%` under 10% cap |

---

## What Is Verified Today — and Five Real-World Institutional Checks Still Open
- **Pinned Primary Sources:** 30/30 course links (`raw-material/extracted/index.json`) + 8/8 external frontier sources (`raw-material/frontier-sources/index.json`), all SHA-256 verified.
- **MML Validation Gate:** 8/8 packets pass `why_ladder.py validate` (`exit 0`), preserving `review_status: "draft_awaiting_meaning_review"` and `claims_allowed: false` pending human Meaning Review.
- **Zero-GPU Labs:** 8/8 labs pass `python3 labs/run_all_labs.py` (`data/exports/lab-verification-results.json`).
- **NotebookLM Kits:** 24 files (`8 x {notebooklm-source.md, clean-writeup.md, podcast-prompt.txt}`) + `INDEX.md` synced to Google Drive.

## Live Whitepapers, Conference Decks & Investor Pitch

`site/index.html` is the conference's start page, built from the signal-desk-ui kit: one page for each theme, a sources page
with every number, its source and where in it, and the kit's own CSS, one script and fonts in `site/sd-kit/`. It makes
no network request.

The ComputeCredit web app uses the pinned kit stylesheet and fonts from that export for its shared operator shell and
`/welcome` product page. The exported CSS/font copy is stored under `computecredit-os/apps/web/app/welcome/sd-kit/`
with a digest manifest. Run `scripts/sync_web_sd_kit_assets.sh` after changing the checked-in export;
`scripts/build_site_from_kit.sh` runs it after each fresh export.

To rebuild it, with a signal-desk-ui checkout beside this one (run `npm ci` there once):

```bash
scripts/build_site_from_kit.sh ../signal-desk-ui
```

Open `site/index.html` in a browser; the folder also works from any static host. `site/site.json` records the kit
commit and the export date.
