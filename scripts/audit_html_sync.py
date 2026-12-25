#!/usr/bin/env python3
"""End-to-End Parity Auditor: Canonical Markdown <-> Flagship HTML Whitepaper & Decks.

Verifies in one command:
  1. All 15 canonical .md files pass scripts/audit_plain_md.py (0 jargon/cliché/analogy).
  2. site/data/canonical-content.json SHA-256 hashes match all 15 .md files on disk.
  3. All 4 flagship HTML deliverables (whitepaper.html, deck.html, pitch.html, landscape.html):
     - Load the canonical Sense-to-Silicon stylesheet (sense-to-silicon-paper.css / -deck.css).
     - Contain 0 banned jargon/cliché/analogy/ratio terms in visible text.
     - Contain 0 green hex codes.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import audit_plain_md  # noqa: E402

BANNED_GREENS = [r"#2e6b3e", r"#edf4ee", r"#1f5c35", r"#15803d", r"#16a34a"]


def main() -> int:
    # 1. Canonical Markdown audit
    if audit_plain_md.main() != 0:
        return 1

    issues: list[str] = []

    # 2. Verify canonical-content.json matches disk SHA-256 hashes
    manifest_path = os.path.join(REPO, "site/data/canonical-content.json")
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    for doc in manifest.get("documents", []):
        p = os.path.join(REPO, doc["source_path"])
        actual = hashlib.sha256(open(p, "rb").read()).hexdigest()
        if actual != doc["source_sha256"]:
            issues.append(f"SHA-256 drift in {doc['source_path']}: run scripts/build_canonical_manifest.py")

    # 3. Audit all 10 public HTML deliverables
    all_html = [
        ("site/index.html", "sd-kit/sense-to-silicon-paper.css"),
        ("site/whitepaper.html", "sd-kit/sense-to-silicon-paper.css"),
        ("site/deck.html", "sd-kit/sense-to-silicon-deck.css"),
        ("site/pitch.html", "sd-kit/sense-to-silicon-deck.css"),
        ("site/landscape.html", "sd-kit/sense-to-silicon-deck.css"),
        ("site/sota.html", "sd-kit/sense-to-silicon-paper.css"),
        ("site/wave-2.html", "sd-kit/sense-to-silicon-paper.css"),
        ("site/north-star.html", "sd-kit/sense-to-silicon-paper.css"),
        ("site/guide/index.html", "kit/guide-tokens.css"),
        ("site/guide/whitepaper.html", "kit/guide-tokens.css"),
    ]
    for rel, expected_css in all_html:
        raw = open(os.path.join(REPO, rel), encoding="utf-8").read()
        if expected_css not in raw:
            issues.append(f"{rel}: missing Sense-to-Silicon stylesheet {expected_css}")
        if not re.search(r"<svg\b", raw, flags=re.I):
            issues.append(f"{rel}: missing bespoke handcrafted SVG diagram")
        for g in BANNED_GREENS:
            if re.search(g, raw, flags=re.I):
                issues.append(f"{rel}: banned green hex {g}")
        clean = re.sub(r"<(script|style|code)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
        clean = re.sub(r"<[^>]+>", " ", clean)
        for pat in audit_plain_md.BANNED_PROSE_PATTERNS:
            ms = re.findall(pat, clean, flags=re.I)
            if ms:
                issues.append(f"{rel}: {len(ms)}x banned prose term matching {pat!r} (e.g. {ms[0]!r})")

    if issues:
        print(f"HTML SYNC AUDIT FAIL ({len(issues)} issues):")
        for i in issues:
            print("  -", i)
        return 1

    print(f"HTML SYNC AUDIT PASS: {len(all_html)}/{len(all_html)} public HTML pages match canonical markdown rules, SHA-256 manifest, bespoke SVG requirement, and Sense-to-Silicon palette/CSS.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
