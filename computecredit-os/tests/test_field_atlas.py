"""Integrity, provenance, and zero-cliche tests for ComputeCredit OS Field Atlas."""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ROOT.parent
ATLAS_JSON = ROOT / "apps" / "web" / "data" / "field-atlas.json"
ATLAS_TSX = ROOT / "apps" / "web" / "components" / "field-atlas-studio.tsx"
ENTRYPOINT = ROOT / "apps" / "api" / "entrypoint.sh"
MML_DIR = REPO_ROOT / "mml"

BANNED_CLICHES = (
    r"\brevolutionary\b",
    r"\bparadigm shift\b",
    r"\bstate-of-the-art\b",
    r"\bholistic\b",
    r"\bunlocks\b",
    r"\bseamless\b",
    r"\bgame-changer\b",
    r"\bsynergy\b",
    r"\bcutting-edge\b",
    r"\bmore robust\b",
    r"\bmore efficient\b",
    r"\bworks better\b",
    r"\bbetter performance\b",
    r"\bhigher accuracy\b",
    r"\bmore scalable\b",
    r"\becosystem\b",
)


def test_field_atlas_matches_all_mml_packets_and_preserves_review_gates():
    data = json.loads(ATLAS_JSON.read_text(encoding="utf-8"))
    summary = data["summary"]
    assert summary["pillars"] == 6
    assert summary["subtopics"] == 24
    assert summary["open_problems"] == 12
    assert summary["solution_approaches"] == 12
    assert summary["open_external_gates"] == 5

    mml_slugs = sorted(p.stem for p in MML_DIR.glob("*.json"))
    atlas_slugs = sorted(p["slug"] for p in data["packets"])
    assert atlas_slugs == mml_slugs
    assert len(data["labs"]) == 12

    for pkt in data["packets"]:
        assert pkt["evidence"]["source"], pkt["slug"]
        assert len(pkt["evidence"]["source_sha256"]) == 64, pkt["slug"]
        if pkt["review_status"] == "draft_awaiting_meaning_review":
            assert pkt["claims_allowed"] is False, pkt["slug"]


def test_field_atlas_has_zero_banned_cliches():
    for path in (ATLAS_JSON, ATLAS_TSX):
        text = path.read_text(encoding="utf-8")
        for pat in BANNED_CLICHES:
            assert not re.search(pat, text, re.I), f"{path.name} matched {pat}"


def test_entrypoint_wires_multiworker_and_graceful_shutdown():
    text = ENTRYPOINT.read_text(encoding="utf-8")
    assert "UVICORN_WORKERS" in text
    assert "--workers" in text
    assert "--proxy-headers" in text
    assert "--timeout-graceful-shutdown" in text
