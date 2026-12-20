"""Deterministic integer-cent Wave 2 Institutional Tabletop & Replay Kernel.

Models all four Wave 2 institutional stress/tabletop scenarios in exact integer
cents and seals each result as a canonical SHA-256 `computecredit-tabletop-rehearsal/1`
artifact. Every output is explicitly labeled `SYNTHETIC_TABLETOP_REHEARSAL` and
keeps all external institutional gates open.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

ScenarioId = Literal[
    "syndicate_waiver_rehearsal",
    "ddtl_serial_gate_rehearsal",
    "credit_tier_pricing_rehearsal",
    "colo_step_in_tabletop",
]


TABLETOP_REHEARSAL_FORMAT = "computecredit-tabletop-rehearsal/1"
EVIDENCE_CLASS = "SYNTHETIC_TABLETOP_REHEARSAL"
INSTITUTIONAL_GATE_STATUS = "OPEN_AWAITING_AUTHORIZED_EVIDENCE"


def _div_round_half_up(numerator: int, denominator: int) -> int:
    if denominator <= 0:
        raise ValueError("denominator must be positive")
    if numerator < 0:
        return -(((-numerator) * 2 + denominator) // (2 * denominator))
    return (numerator * 2 + denominator) // (2 * denominator)


def _canonical_sha256(payload: dict[str, Any]) -> str:
    raw = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


PRESETS: dict[ScenarioId, dict[str, Any]] = {
    "syndicate_waiver_rehearsal": {
        "scenario_id": "syndicate_waiver_rehearsal",
        "gate_target": "Gate 1 · Waiver & Syndicate Voting Replay",
        "title": "Syndicate Majority Waiver vs. Silent Sub-Participant",
        "fundamental_limit": "incentive_or_proxy_gap",
        "defaults": {
            "facility_cents": 250_000_000_00,
            "lead_vote_bps": 6000,
            "sub_participant_share_bps": 3000,
            "delay_extra_haircut_bps": 3700,
        },
    },
    "ddtl_serial_gate_rehearsal": {
        "scenario_id": "ddtl_serial_gate_rehearsal",
        "gate_target": "Gate 1 · Draw & Delay Replay",
        "title": "Serial-Gated DDTL vs. Quote-Released Draw",
        "fundamental_limit": "feedback_or_delay",
        "defaults": {
            "facility_cents": 725_000_000_00,
            "all_in_rate_bps": 450,
            "undrawn_fee_bps": 27,
            "idle_days": 90,
            "quote_tranche_bps": 3333,
        },
    },
    "credit_tier_pricing_rehearsal": {
        "scenario_id": "credit_tier_pricing_rehearsal",
        "gate_target": "Underwriting Credit-Tier Pricing",
        "title": "Investment-Grade vs. Weaker Offtaker Advance & Spread",
        "fundamental_limit": "information",
        "defaults": {
            "cluster_cost_cents": 100_000_000_00,
            "ig_rate_bps": 636,
            "weak_rate_bps": 873,
            "ig_advance_bps": 8000,
            "weak_advance_bps": 5000,
        },
    },
    "colo_step_in_tabletop": {
        "scenario_id": "colo_step_in_tabletop",
        "gate_target": "Gate 4 · Partner Recovery Tabletop",
        "title": "Colocation Landlord Step-In vs. Forced Liquidation",
        "fundamental_limit": "boundary_constraint",
        "defaults": {
            "loan_balance_cents": 100_000_000_00,
            "step_in_recovery_bps": 8950,
            "forced_liq_recovery_bps": 4500,
        },
    },
}


def run_tabletop_rehearsal(
    scenario_id: ScenarioId,
    params: dict[str, int] | None = None,
) -> dict[str, Any]:
    if scenario_id not in PRESETS:
        raise ValueError(f"Unknown scenario_id: {scenario_id}")
    preset = PRESETS[scenario_id]
    merged: dict[str, int] = {**preset["defaults"], **(params or {})}

    if scenario_id == "syndicate_waiver_rehearsal":
        facility_cents = max(100, int(merged["facility_cents"]))
        lead_vote_bps = max(0, min(10000, int(merged["lead_vote_bps"])))
        sub_share_bps = max(0, min(10000, int(merged["sub_participant_share_bps"])))
        haircut_bps = max(0, min(10000, int(merged["delay_extra_haircut_bps"])))
        waiver_passes = lead_vote_bps > 5000
        sub_exposure_cents = _div_round_half_up(facility_cents * sub_share_bps, 10000)
        sub_extra_loss_cents = (
            _div_round_half_up(sub_exposure_cents * haircut_bps, 10000)
            if waiver_passes
            else 0
        )
        outcomes = {
            "facility_cents": facility_cents,
            "lead_vote_bps": lead_vote_bps,
            "majority_waiver_passes_over_objection": waiver_passes,
            "sub_participant_direct_vote_bps": 0,
            "sub_participant_exposure_cents": sub_exposure_cents,
            "sub_participant_extra_loss_cents": sub_extra_loss_cents,
            "conservation_check_passed": (
                0 <= sub_extra_loss_cents <= sub_exposure_cents <= facility_cents
            ),
        }
    elif scenario_id == "ddtl_serial_gate_rehearsal":
        facility_cents = max(100, int(merged["facility_cents"]))
        rate_bps = max(0, int(merged["all_in_rate_bps"]))
        fee_bps = max(0, int(merged["undrawn_fee_bps"]))
        idle_days = max(1, int(merged["idle_days"]))
        quote_bps = max(0, min(10000, int(merged["quote_tranche_bps"])))
        lump_idle_cents = _div_round_half_up(facility_cents * rate_bps * idle_days, 10000 * 365)
        ddtl_fee_cents = _div_round_half_up(facility_cents * fee_bps * idle_days, 10000 * 365)
        carry_saved_cents = lump_idle_cents - ddtl_fee_cents
        stranded_quote_cents = _div_round_half_up(facility_cents * quote_bps, 10000)
        outcomes = {
            "facility_cents": facility_cents,
            "lump_sum_idle_interest_cents": lump_idle_cents,
            "ddtl_undrawn_fee_cents": ddtl_fee_cents,
            "carry_saved_by_ddtl_cents": carry_saved_cents,
            "stranded_debt_quote_draw_cents": stranded_quote_cents,
            "stranded_debt_lta_gated_cents": 0,
            "conservation_check_passed": (
                ddtl_fee_cents + carry_saved_cents == lump_idle_cents
            ),
        }
    elif scenario_id == "credit_tier_pricing_rehearsal":
        cluster_cents = max(100, int(merged["cluster_cost_cents"]))
        ig_rate_bps = max(0, int(merged["ig_rate_bps"]))
        weak_rate_bps = max(0, int(merged["weak_rate_bps"]))
        ig_adv_bps = max(0, min(10000, int(merged["ig_advance_bps"])))
        weak_adv_bps = max(0, min(10000, int(merged["weak_advance_bps"])))
        ig_debt_cents = _div_round_half_up(cluster_cents * ig_adv_bps, 10000)
        weak_debt_cents = _div_round_half_up(cluster_cents * weak_adv_bps, 10000)
        ig_equity_cents = cluster_cents - ig_debt_cents
        weak_equity_cents = cluster_cents - weak_debt_cents
        spread_gap_bps = weak_rate_bps - ig_rate_bps
        annual_penalty_cents = _div_round_half_up(cluster_cents * spread_gap_bps, 10000)
        outcomes = {
            "cluster_cost_cents": cluster_cents,
            "spread_gap_bps": spread_gap_bps,
            "ig_equity_required_cents": ig_equity_cents,
            "weak_equity_required_cents": weak_equity_cents,
            "extra_equity_cushion_cents": weak_equity_cents - ig_equity_cents,
            "annual_interest_penalty_per_cluster_cents": annual_penalty_cents,
            "conservation_check_passed": (
                ig_debt_cents + ig_equity_cents == cluster_cents
                and weak_debt_cents + weak_equity_cents == cluster_cents
            ),
        }
    else:
        loan_cents = max(100, int(merged["loan_balance_cents"]))
        step_in_bps = max(0, min(10000, int(merged["step_in_recovery_bps"])))
        forced_bps = max(0, min(10000, int(merged["forced_liq_recovery_bps"])))
        step_in_cents = _div_round_half_up(loan_cents * step_in_bps, 10000)
        forced_cents = _div_round_half_up(loan_cents * forced_bps, 10000)
        step_in_loss_cents = loan_cents - step_in_cents
        forced_loss_cents = loan_cents - forced_cents
        advantage_cents = step_in_cents - forced_cents
        outcomes = {
            "loan_balance_cents": loan_cents,
            "step_in_net_recovery_cents": step_in_cents,
            "forced_liq_net_recovery_cents": forced_cents,
            "recovery_advantage_cents": advantage_cents,
            "step_in_principal_loss_cents": step_in_loss_cents,
            "forced_liq_principal_loss_cents": forced_loss_cents,
            "conservation_check_passed": (
                step_in_cents + step_in_loss_cents == loan_cents
                and forced_cents + forced_loss_cents == loan_cents
            ),
        }

    body = {
        "format": TABLETOP_REHEARSAL_FORMAT,
        "evidence_class": EVIDENCE_CLASS,
        "institutional_gate_status": INSTITUTIONAL_GATE_STATUS,
        "scenario_id": scenario_id,
        "gate_target": preset["gate_target"],
        "title": preset["title"],
        "fundamental_limit": preset["fundamental_limit"],
        "inputs": merged,
        "outcomes": outcomes,
        "scope_boundary": (
            "Deterministic integer-cent rehearsal for second-officer and partner tabletop review. "
            "A SHA-256 digest proves byte equality only, not legal authority, settlement, or institutional acceptance."
        ),
    }
    return {
        **body,
        "artifact_sha256": _canonical_sha256(body),
    }


def verify_tabletop_rehearsal(
    artifact: dict[str, Any],
    *,
    trust_bundle: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify a sealed `computecredit-tabletop-rehearsal/1` artifact offline.

    Checks canonical SHA-256 integrity, synthetic evidence labeling, exact-cent
    conservation, deterministic re-execution against the declared inputs, and
    (when present) Ed25519 attestation signature and pinned signing trust bundle.
    Fails closed on any tampered cent, input, metadata field, signature, or digest.
    """
    if not isinstance(artifact, dict):
        raise ValueError("Tabletop rehearsal artifact must be a JSON object")
    if artifact.get("format") != TABLETOP_REHEARSAL_FORMAT:
        raise ValueError(f"Unsupported tabletop rehearsal format: {artifact.get('format')!r}")
    if artifact.get("evidence_class") != EVIDENCE_CLASS:
        raise ValueError(f"Unexpected evidence_class: {artifact.get('evidence_class')!r}")
    if artifact.get("institutional_gate_status") != INSTITUTIONAL_GATE_STATUS:
        raise ValueError(
            f"Unexpected institutional_gate_status: {artifact.get('institutional_gate_status')!r}"
        )

    declared_sha = artifact.get("artifact_sha256")
    if not isinstance(declared_sha, str) or len(declared_sha) != 64:
        raise ValueError("Tabletop rehearsal artifact is missing a valid 64-hex artifact_sha256")

    body = {k: v for k, v in artifact.items() if k not in ("artifact_sha256", "attestation")}
    computed_sha = _canonical_sha256(body)
    if computed_sha != declared_sha:
        raise ValueError(
            f"Tabletop rehearsal artifact_sha256 mismatch ({computed_sha} != {declared_sha})"
        )

    scenario_id = artifact.get("scenario_id")
    if scenario_id not in PRESETS:
        raise ValueError(f"Unknown scenario_id in tabletop rehearsal: {scenario_id!r}")

    inputs = artifact.get("inputs")
    if not isinstance(inputs, dict) or any(
        isinstance(v, bool) or not isinstance(v, int) for v in inputs.values()
    ):
        raise ValueError("Tabletop rehearsal inputs must be a mapping of integer values")

    replayed = run_tabletop_rehearsal(scenario_id, inputs)
    unsigned_artifact = {**body, "artifact_sha256": declared_sha}
    if replayed != unsigned_artifact:
        raise ValueError(
            "Tabletop rehearsal outcomes or metadata do not match deterministic integer-cent replay"
        )
    if replayed["outcomes"].get("conservation_check_passed") is not True:
        raise ValueError("Tabletop rehearsal failed integer-cent conservation check")

    attestation_verified = False
    signer_role: str | None = None
    key_id: str | None = None
    trust_status = "UNSIGNED_SYNTHETIC_REHEARSAL"

    attestation = artifact.get("attestation")
    if attestation is not None:
        if not isinstance(attestation, dict):
            raise ValueError("Tabletop rehearsal attestation must be a JSON object")
        from apps.api.security.attestation import verify_attestation

        verified_att = verify_attestation(
            computed_sha,
            attestation,
            trust_bundle=trust_bundle,
        )
        attestation_verified = True
        signer_role = verified_att.get("signer_role")
        key_id = verified_att.get("key_id")
        if verified_att.get("trust_status") is not None:
            trust_status = f"TRUSTED_{str(verified_att['trust_status']).upper()}_KEY"
        else:
            trust_status = "SIGNED_UNPINNED_KEY"

    return {
        "format": TABLETOP_REHEARSAL_FORMAT,
        "scenario_id": scenario_id,
        "gate_target": replayed["gate_target"],
        "artifact_sha256": computed_sha,
        "conservation_check_passed": True,
        "attestation_verified": attestation_verified,
        "signer_role": signer_role,
        "key_id": key_id,
        "trust_status": trust_status,
        "institutional_acceptance": False,
    }
