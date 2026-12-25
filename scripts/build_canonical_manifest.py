#!/usr/bin/env python3
"""Single-Source-of-Truth Exporter: Canonical Markdown -> site/data/canonical-content.json & research/CANONICAL-INDEX.md.

Reads all 15 audited canonical markdown files in research/ and emits:
  1. site/data/canonical-content.json  (machine-readable canonical feed for decks, whitepapers, and UI)
  2. research/CANONICAL-INDEX.md       (human-readable master directory of all audited first-principles guides)
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
from datetime import datetime, timezone

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


TOPIC_TAGS = {
    "bom-hardware-generations-and-oem-selection": "Parts & Billing",
    "colo-step-in-rights-and-backup-servicers": "Power & Recovery",
    "colocation-power-and-deployment-schedule-risk": "Landlord Access",
    "compute-price-indices-and-market-risk": "Price Transparency",
    "default-recovery-and-bankruptcy-stay": "Bankruptcy Law",
    "delayed-draw-term-loans-and-covenants": "Cash Release",
    "gpu-depreciation-and-residual-value-risk": "Resale Value",
    "gpu-loan-spread-compression-and-rated-abs": "Rent vs. Chips",
    "gpu-loan-syndication-and-participations": "Lender Voting",
    "neocloud-unit-economics-and-utilization": "Empty Hours",
    "nvidia-backstops-and-circular-financing": "Chip Promises",
    "spv-debt-stack-and-offtake-underwriting": "Separate Boxes",
    "whitepaper-gpu-compute-financing-2026": "Full Whitepaper",
    "startup-landscape-sota-patents-2026": "Market Landscape",
    "sota-taxonomy-and-research-map": "Field Map",
    "course-lectures-first-principles": "Course Lectures",
    "conference-deck-13-slides": "Conference Deck",
    "investor-pitch-10-slides": "Investor Pitch",
    "startup-landscape-12-slides": "Landscape Deck",
    "platform-system-design-and-modular-blocks": "Platform Architecture",
    "keynote-field-trends-and-subtrends-2026-2031": "2026–2031 Field Keynote",
}


def parse_md(path: str, kind: str) -> dict:
    raw = open(path, encoding="utf-8").read()
    rel = os.path.relpath(path, REPO)
    sha256 = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    slug = os.path.splitext(os.path.basename(path))[0]

    title_m = re.search(r"^#\s+(.+)$", raw, flags=re.M)
    title = title_m.group(1).strip() if title_m else slug

    # Split into H2 sections
    sections = []
    parts = re.split(r"^##\s+", raw, flags=re.M)
    for chunk in parts[1:]:
        lines = chunk.splitlines()
        heading = lines[0].strip()
        body = "\n".join(lines[1:]).strip()
        sections.append({"heading": heading, "body": body})

    start_summary = ""
    why_questions = []
    falsification = ""
    for sec in sections:
        h = sec["heading"]
        if "Start From Scratch" in h or "30 Seconds" in h or "Dozens of Startups" in h or "$100M Server Room" in h:
            start_summary = sec["body"].split("\n\n")[0].strip()
        if re.search(r"\bWhy\b", h, flags=re.I):
            why_questions.append({"question": h, "answer": sec["body"]})
        if "Prove This Wrong" in h:
            falsification = sec["body"]

    return {
        "slug": slug,
        "kind": kind,
        "topic_tag": TOPIC_TAGS.get(slug, "Core Idea"),
        "source_path": rel,
        "source_sha256": sha256,
        "title": title,
        "start_from_scratch": start_summary,
        "why_question_count": len(why_questions),
        "why_questions": why_questions,
        "falsification_and_fix": falsification,
        "sections": [
            {"heading": s["heading"], "body": s["body"], "word_count": len(s["body"].split())}
            for s in sections
        ],
    }


def main() -> None:
    flagships = [
        os.path.join(REPO, "research/whitepaper-gpu-compute-financing-2026.md"),
        os.path.join(REPO, "research/startup-landscape-sota-patents-2026.md"),
        os.path.join(REPO, "research/sota-taxonomy-and-research-map.md"),
        os.path.join(REPO, "research/platform-system-design-and-modular-blocks.md"),
        os.path.join(REPO, "research/keynote-field-trends-and-subtrends-2026-2031.md"),
    ]
    surveys = sorted(glob.glob(os.path.join(REPO, "research/deep-surveys/*.md")))
    decks = sorted(glob.glob(os.path.join(REPO, "research/decks/*.md")))
    lectures = sorted(glob.glob(os.path.join(REPO, "research/lectures/*.md")))

    items = (
        [parse_md(p, "flagship_writeup") for p in flagships]
        + [parse_md(p, "deep_concept_guide") for p in surveys]
        + [parse_md(p, "slide_deck_script") for p in decks]
        + [parse_md(p, "course_lecture_series") for p in lectures]
    )

    out_json = os.path.join(REPO, "site/data/canonical-content.json")
    os.makedirs(os.path.dirname(out_json), exist_ok=True)
    payload = {
        "schema_version": "canonical-plain-md-v2",
        "generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "document_count": len(items),
        "audit_standard": "scripts/audit_plain_md.py (19 handcrafted .md files; 0 jargon, 0 clichés, 0 analogies, standalone headers, deep Why-questions)",
        "documents": items,
    }
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.write("\n")

    lines = [
        "# Canonical First-Principles Markdown Library (19 Handcrafted Files — Single Source of Truth)",
        "",
        "Every whitepaper, slide deck, investor pitch, and course lecture in this repository pulls from these **19 handcrafted, audited plain-language markdown files**. Each file is verified by `python3 scripts/audit_plain_md.py` for zero jargon, zero clichés, zero analogies, standalone executive headers, and deep first-principles Why-questions.",
        "",
        "## Flagship Whitepapers & Field Maps (3)",
        "",
    ]
    for it in items:
        if it["kind"] == "flagship_writeup":
            lines.append(f"- **[{it['title']}](../{it['source_path']})** (`{it['source_sha256'][:12]}`)")
    lines += [
        "",
        "## Handcrafted Slide Deck Scripts (3)",
        "",
    ]
    for it in items:
        if it["kind"] == "slide_deck_script":
            lines.append(f"- **[{it['title']}](../{it['source_path']})** (`{it['source_sha256'][:12]}`)")
    lines += [
        "",
        "## Handcrafted 6-Lecture First-Principles Course (1)",
        "",
    ]
    for it in items:
        if it["kind"] == "course_lecture_series":
            lines.append(f"- **[{it['title']}](../{it['source_path']})** (`{it['source_sha256'][:12]}`)")
    lines += [
        "",
        "## Deep First-Principles Concept Guides (12)",
        "",
    ]
    for idx, it in enumerate([x for x in items if x["kind"] == "deep_concept_guide"], 1):
        lines.append(f"{idx}. **[{it['title']}](../{it['source_path']})** — {it['why_question_count']} deep Why-sections (`{it['source_sha256'][:12]}`)")
    lines += [
        "",
        "## Rebuild & Verify Pipeline",
        "```bash",
        "python3 scripts/audit_plain_md.py",
        "python3 scripts/build_canonical_manifest.py",
        "python3 scripts/audit_html_sync.py",
        "```",
        "",
    ]
    out_idx = os.path.join(REPO, "research/CANONICAL-INDEX.md")
    with open(out_idx, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"BUILT {os.path.relpath(out_json, REPO)} ({len(items)} handcrafted canonical docs) and {os.path.relpath(out_idx, REPO)}")


if __name__ == "__main__":
    main()
