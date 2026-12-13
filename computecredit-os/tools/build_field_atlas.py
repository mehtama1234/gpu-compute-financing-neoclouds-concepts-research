#!/usr/bin/env python3
"""Compile ComputeCredit OS Field Atlas bundle from pinned repo MML packets and Zero-GPU labs."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
MML_DIR = REPO_ROOT / "mml"
LABS_PATH = REPO_ROOT / "data" / "exports" / "lab-verification-results.json"
OUT_PATH = REPO_ROOT / "computecredit-os" / "apps" / "web" / "data" / "field-atlas.json"

PILLARS: list[dict[str, Any]] = [
    {
        "id": "pillar-1",
        "station": "01",
        "title": "Capital Structure, Ring-Fenced SPVs & Credit Pricing",
        "short_title": "SPVs & Pricing",
        "limit": "information",
        "operational_route": "/portfolio/abs-pools",
        "operational_label": "Open ABS Pools & Credit Tiers",
        "plain_summary": (
            "Lenders price the verified credit of the tenant renting the GPUs, not guesses about used-chip resale. "
            "Ring-fencing an investment-grade contract inside a dedicated vehicle cut spreads by 737 basis points between 2023 and 2026 "
            "and lowered the required upfront cash cushion from $50M to $20M on a $100M cluster."
        ),
        "subtopics": [
            "Ring-fenced SPVs vs. parent corporate debt (6.5% SPV IG vs. 12.75% private credit & 14.04% parent yield)",
            "Take-or-pay contracts vs. spot cash flows (cancellation drops DSCR from 1.29x to 0.58x)",
            "2023-to-2026 credit-tier spread compression (6.36% IG all-in vs. 8.73% weaker buyer)",
            "Rated GPU ABS & advance-rate cushions (80% advance / $20M equity vs. 50% advance / $50M equity)",
        ],
        "open_problems": [
            "Pricing renewal and default risk for unrated AI-lab offtakers lacking multi-cycle loss history",
            "Sizing correlated concentration when two or three cloud buyers back most rated SPV and ABS tranches",
        ],
        "solution_approaches": [
            "Bankruptcy-remote SPV lockboxes + DSCR cash sweeps routing tenant rent directly to lenders (lab01)",
            "Credit-tier advance-rate haircuts + SHA-256 pinned contract underwriting (lab11, ComputeCredit OS)",
        ],
        "packet_slugs": [
            "spv-debt-stack-and-offtake-underwriting",
            "gpu-loan-spread-compression-and-rated-abs",
        ],
        "lab_ids": [
            "lab01_spv_debt_stack",
            "lab11_spread_compression_and_offtaker_rating",
        ],
    },
    {
        "id": "pillar-2",
        "station": "02",
        "title": "Loan Syndication, Voting Rights & Serial-Gated Draws (DDTLs)",
        "short_title": "Syndicate & DDTL",
        "limit": "incentive_or_proxy_gap",
        "operational_route": "/boards",
        "operational_label": "Open Credit Boards & Close Flow",
        "plain_summary": (
            "Two contract choices govern build-phase risk: whether a backer holds a direct voting seat instead of a silent side slice, "
            "and whether cash leaves only after an independent Technical Advisor checks power and rack serial numbers."
        ),
        "subtopics": [
            "Lead bank seat share (72.41% bank lead seats; 0 insurer lead seats vs. 4 participant seats)",
            "Direct assignment vs. silent sub-participation (0.0% direct vote at the borrower table)",
            "Majority waiver asymmetry (60.0% lead vote passes waiver over objection; $27.75M extra loss modeled)",
            "DDTL undrawn fees & LTA serial gates ($7.54M 90-day carry saved; $0 vs. $241.67M stranded debt)",
        ],
        "open_problems": [
            "Designing pass-through voting and veto carve-outs so silent backers cannot be forced into uncompensated extensions",
            "Binding physical rack serial numbers, power telemetry, and signed LTA checks straight to draw wires",
        ],
        "solution_approaches": [
            "Direct lender-of-record assignment or binding sub-participant veto clauses on waivers (lab09)",
            "Serial-gated DDTL release requiring independent LTA sign-off before any wire leaves (lab10)",
        ],
        "packet_slugs": [
            "gpu-loan-syndication-and-participations",
            "delayed-draw-term-loans-and-covenants",
        ],
        "lab_ids": [
            "lab09_syndicate_voting_and_participation",
            "lab10_ddtl_commitment_and_covenant_breach",
        ],
    },
    {
        "id": "pillar-3",
        "station": "03",
        "title": "Hardware Generations, BOM Auditing & Economic Depreciation",
        "short_title": "BOM & Decay",
        "limit": "boundary_constraint",
        "operational_route": "/collateral",
        "operational_label": "Open Collateral & Residual Curves",
        "plain_summary": (
            "Accounting books spread GPU depreciation evenly over 4 to 6 years while real resale prices drop 30% to 60% after a newer chip launches. "
            "Overpaying on the day-one bill of materials or skipping transferable OEM warranties widens that gap immediately."
        ),
        "subtopics": [
            "Accounting book value vs. market resale ($5.0M book vs. $3.01M market resale at year 3 on $10M)",
            "Peak economic LTV trap (70% day-1 loan climbs to 93.5% economic LTV in year 2)",
            "Bill-of-Materials (BOM) inflation (12.5% overcharge lifts true day-1 LTV from 70.0% to 78.7%)",
            "Tier-1 OEM transferable warranties ($9.86M vs. $6.81M year-2 resale; $3.05M liquidity advantage)",
        ],
        "open_problems": [
            "Forecasting multi-generation residual curves across Hopper, Blackwell, and Rubin as training vs. inference demand splits",
            "Measuring teardown, shipping, and re-commissioning discounts on integrated liquid-cooled racks",
        ],
        "solution_approaches": [
            "Front-loaded principal amortization faster than market resale decay during years 1 to 3 (lab02)",
            "Independent BOM price-book audits pre-wire + mandatory Tier-1 OEM transferable warranties (lab07)",
        ],
        "packet_slugs": [
            "gpu-depreciation-and-residual-value-risk",
            "bom-hardware-generations-and-oem-selection",
        ],
        "lab_ids": [
            "lab02_gpu_depreciation_ltv",
            "lab07_bom_oem_haircut",
        ],
    },
    {
        "id": "pillar-4",
        "station": "04",
        "title": "Neocloud Unit Economics, Perishable Hours & Compute Price Indices",
        "short_title": "Hours & Indices",
        "limit": "waiting_or_movement",
        "operational_route": "/oracle/rentals",
        "operational_label": "Open Observed Rental Oracle",
        "plain_summary": (
            "An unrented GPU-hour vanishes forever while debt, power, and hosting meters run continuously. "
            "Meanwhile, thin hourly rental indices can be moved cheaply unless participant share caps and arm's-length proofs are enforced."
        ),
        "subtopics": [
            "Perishable capacity vs. continuous fixed meters ($1.565M/mo fixed meter on 1,024 H100s)",
            "The ~70% utilization breakeven cliff (85% to 55% busy swings monthly cash from +$341k to -$332k)",
            "Paper Adjusted EBITDA vs. mandatory cash debt service",
            "Thin-market indices & restatements (-10.77% restatement; 83.1% days revised; $480 lifts uncapped VWAP 5.71%)",
        ],
        "open_problems": [
            "Building an offline-verifiable compute price oracle backed by permissioned arm's-length trades (Open Gate 5)",
            "Sizing hybrid own-baseline plus rent-peak capacity portfolios under uncertain AI demand",
        ],
        "solution_approaches": [
            "Multi-year take-or-pay baseline contracts + debt-service cash reserves sized to fixed meters (lab03)",
            "10% participant share-capped VWAP governance cutting thin-window lift from 5.71% to 2.0% (lab08)",
        ],
        "packet_slugs": [
            "neocloud-unit-economics-and-utilization",
            "compute-price-indices-and-market-risk",
        ],
        "lab_ids": [
            "lab03_neocloud_utilization_cliff",
            "lab08_compute_index_manipulation",
        ],
    },
    {
        "id": "pillar-5",
        "station": "05",
        "title": "Colocation Power, Schedule Slippage & Landlord Step-In Rights",
        "short_title": "Power & Step-In",
        "limit": "boundary_constraint",
        "operational_route": "/radar",
        "operational_label": "Open Credit Radar & Triggers",
        "plain_summary": (
            "GPUs earn rent only while plugged into power and cooling inside someone else's building. "
            "Substation delays can cancel customer contracts before day one, and missing a landlord step-in agreement turns default into a 45% fire sale."
        ),
        "subtopics": [
            "Colocation license vs. statutory real-estate lease (no statutory tenant protection)",
            "Provider liability caps (3-month fee cap = $0.9M on $25M hardware, leaving a $24.1M gap)",
            "Substation Ready-for-Service slippage (45-day slip breaches 150-day cutoff; +$1.57M extra carry)",
            "Tri-party landlord step-in & warm backup operators (89.5% vs. 45.0% forced liquidation; +$44.5M per $100M)",
        ],
        "open_problems": [
            "Running live recovery tabletop drills with named colocation landlords and backup operators (Open Gate 4)",
            "Quantifying utility interconnection and high-voltage transformer queue tail delays pre-close",
        ],
        "solution_approaches": [
            "Milestone-buffered RFS covenants & liquidated-damages triggers aligned to substation lead times (lab05)",
            "Pre-signed landlord step-in rights + warm backup operator retainers executed before closing (lab12)",
        ],
        "packet_slugs": [
            "colocation-power-and-deployment-schedule-risk",
            "colo-step-in-rights-and-backup-servicers",
        ],
        "lab_ids": [
            "lab05_colocation_schedule_delay",
            "lab12_colo_step_in_and_backup_servicer",
        ],
    },
    {
        "id": "pillar-6",
        "station": "06",
        "title": "Chip-Maker Backstops, Insurance Gaps & Bankruptcy Stay Recovery",
        "short_title": "Backstops & Stay",
        "limit": "feedback_or_delay",
        "operational_route": "/security/verify",
        "operational_label": "Open Offline Verifier & Custody",
        "plain_summary": (
            "Chip-maker demand support covers unsold hours and rent, not used-GPU resale prices. "
            "Property policies carry large percentage deductibles and pay zero for market price drops, while Chapter 11 offers no 60-day aircraft rule."
        ),
        "subtopics": [
            "Vendor demand backstops ($36B unsold capacity, $3.5B rent, $105B campus cap) vs. zero resale floor",
            "Catastrophe deductibles (2-5% hurricane = $0.72M-$1.8M; 10-15% earthquake = $3.6M-$5.4M on $36M) & 80% coinsurance",
            "EDP property insurance vs. Residual Value Insurance ($0.05M vs. $1.2M net lender loss on year-3 crash)",
            "Chapter 11 automatic stay (15-month stay cuts recovery from 88.0% to 56.6%, adding $9.41M delay loss)",
        ],
        "open_problems": [
            "Underwriting non-circular Residual Value Insurance without tying insurer solvency to the same chip vendor",
            "Structuring bankruptcy-remote collateral transfers that survive contested Chapter 11 stays without Section 1110",
        ],
        "solution_approaches": [
            "Separate independent RVI resale floors + pre-funded cash deductible reserves (lab06)",
            "Pre-agreed out-of-court step-in playbooks inside bankruptcy-remote SPVs (lab04, lab12)",
        ],
        "packet_slugs": [
            "nvidia-backstops-and-circular-financing",
            "default-recovery-and-bankruptcy-stay",
        ],
        "lab_ids": [
            "lab06_vendor_backstop_vs_rvi",
            "lab04_bankruptcy_stay_recovery",
        ],
    },
]


def main() -> None:
    labs_raw = json.loads(LABS_PATH.read_text(encoding="utf-8")).get("labs", [])
    labs_by_id: dict[str, dict[str, Any]] = {}
    for lab in labs_raw:
        flat_metrics: dict[str, str | int | float | bool] = {}
        for k, v in (lab.get("metrics") or {}).items():
            if isinstance(v, (str, int, float, bool)):
                flat_metrics[k] = v
        labs_by_id[lab["lab_id"]] = {
            "lab_id": lab["lab_id"],
            "topic": lab.get("topic", lab["lab_id"]),
            "fundamental_limit": lab.get("fundamental_limit", "boundary_constraint"),
            "takeaway": lab.get("takeaway", ""),
            "metrics": flat_metrics,
        }

    packets: list[dict[str, Any]] = []
    for jf in sorted(MML_DIR.glob("*.json")):
        p = json.loads(jf.read_text(encoding="utf-8"))
        wl = p.get("why_ladder") or {}
        fam = p.get("familiar_situation") or {}
        tr = p.get("transfer") or {}
        rb = p.get("rubric") or {}
        ev = p.get("evidence") or {}
        rev = p.get("revision_data") or {}
        terms = []
        for t in p.get("precise_terms") or []:
            if isinstance(t, str):
                terms.append({"term": t, "plain_anchor": ""})
            elif isinstance(t, dict):
                terms.append({
                    "term": t.get("term") or t.get("name") or "",
                    "plain_anchor": t.get("plain_anchor") or t.get("plain_meaning") or t.get("meaning") or "",
                })
        packets.append({
            "slug": jf.stem,
            "id": p.get("id", jf.stem),
            "title": p.get("title", jf.stem),
            "question_and_purpose": p.get("question_and_purpose", ""),
            "everyday_words": p.get("everyday_words") or [],
            "layer_1_plain_answer": p.get("layer_1_plain_answer", ""),
            "answer_changing_condition": p.get("answer_changing_condition") or p.get("boundary") or "",
            "why_ladder": {
                "what_changed": wl.get("what_changed", ""),
                "why_it_helps": wl.get("why_it_helps", ""),
                "why_that_matters": wl.get("why_that_matters", ""),
                "fundamental_limit": wl.get("fundamental_limit", "boundary_constraint"),
                "simple_picture": wl.get("simple_picture", ""),
                "disproof_test": wl.get("disproof_test", ""),
            },
            "familiar_situation": {
                "example": fam.get("example", ""),
                "what_analogy_does_not_preserve": fam.get("what_analogy_does_not_preserve", ""),
            },
            "transfer": {
                "scenario": tr.get("scenario", ""),
                "question": tr.get("question", ""),
            },
            "rubric": {
                "strong": rb.get("strong", ""),
                "partial": rb.get("partial", ""),
                "misconception": rb.get("misconception", ""),
            },
            "precise_terms": terms,
            "evidence": {
                "source": ev.get("source") or p.get("source") or "",
                "source_sha256": ev.get("source_sha256") or p.get("source_sha256") or "",
                "inspection_scope": ev.get("inspection_scope") or p.get("inspection_scope") or "complete_source_read",
                "what_proof_does_not_establish": ev.get("what_proof_does_not_establish", ""),
            },
            "review_status": rev.get("review_status", "draft_awaiting_meaning_review"),
            "claims_allowed": bool(rev.get("claims_allowed", False)),
        })

    payload = {
        "summary": {
            "pillars": len(PILLARS),
            "subtopics": sum(len(p["subtopics"]) for p in PILLARS),
            "open_problems": sum(len(p["open_problems"]) for p in PILLARS),
            "solution_approaches": sum(len(p["solution_approaches"]) for p in PILLARS),
            "mml_packets": len(packets),
            "labs": len(labs_by_id),
            "open_external_gates": 5,
        },
        "pillars": PILLARS,
        "packets": packets,
        "labs": labs_by_id,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({len(PILLARS)} pillars, {len(packets)} MML packets, {len(labs_by_id)} labs)")


if __name__ == "__main__":
    main()
