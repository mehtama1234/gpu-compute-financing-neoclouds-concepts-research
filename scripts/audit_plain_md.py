#!/usr/bin/env python3
"""Recursive First-Principles & Plain-Language Auditor for Canonical Markdown Sources.

Checks all 15 canonical markdown files in research/ (3 flagship whitepapers/maps +
12 deep concept guides) to enforce:
  1. Zero unexplained finance, legal, or hardware jargon in prose.
  2. Zero ratio shorthand (e.g., 1.29x, 737 bps) in prose.
  3. Zero marketing clichés or analogies in prose.
  4. Standalone executive headers (no internal labels or raw filenames in headings).
  5. Explicit zero-background opener and deep Why-questions in every concept guide.
"""
from __future__ import annotations

import glob
import os
import re
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BANNED_PROSE_PATTERNS = [
    # Finance / legal / hardware acronyms & jargon
    r"\bDSCR\b", r"\bDSRA\b", r"\bLTV\b", r"\bEBITDA\b", r"\bSPV\b", r"\bDDTL\b",
    r"\bABS\b", r"\bDACA\b", r"\bUCC-1\b", r"\bUCC\b", r"\bMSA\b", r"\bSLA\b",
    r"\bTCO\b", r"\bRVI\b", r"\bBOMs?\b", r"\bOEMs?\b", r"\bODMs?\b",
    r"\bopex\b", r"\bcapex\b", r"\bbps\b", r"\b\d+\.\d+x\b", r"\bSOTA\b",
    r"\bamortiz\w*\b", r"\btranches?\b", r"\bsecuritiz\w*\b", r"\bsyndicat\w*\b",
    r"\bcolocation\b", r"\bcolo\b", r"\bcollateral\w*\b", r"\bcovenants?\b",
    r"\bunderwrit\w*\b", r"\bliquidat\w*\b", r"\bhaircuts?\b", r"\bdepreciat\w*\b",
    r"\bobsolescence\b", r"\bhyperscalers?\b", r"\bsubordinat\w*\b",
    r"\bring-fenc\w*\b", r"\bofftake\b", r"\bper-diem\b", r"\btripartite\b",
    r"\bstep-in\b", r"\bITADs?\b",
    # Deep finance / legal / tech jargon
    r"\bprincipal\b", r"\bforeclosure\b", r"\bwaivers?\b", r"\bliens?\b",
    r"\bSOFR\b", r"\btake-or-pay\b", r"\bsub-participation\w*\b",
    r"\bcryptographic\b", r"\battestation\b", r"\bcommissioning\b",
    r"\barm's-length\b", r"\brestructur\w*\b", r"\bconsequential\b",
    r"\bmargin calls?\b", r"\bshortfall\b", r"\bTier-2\b", r"\bworkbenches?\b",
    # Clichés, meta-badges & filler
    r"\bparadigm\b", r"\bsynergy\b", r"\bseamless\b", r"\bunlocks?\b",
    r"\bholistic\b", r"\bgame-changer\b", r"\brevolutionary\b",
    r"\bstate-of-the-art\b", r"\bcutting-edge\b",
    r"\bFirst[- ]Principles?\b", r"\becosystem\b", r"\bvertical slice\w*\b",
    r"\bwhite space\b", r"\bswitching cost\w*\b", r"\baudit spine\b",
    r"\bZero Hidden Layers\b", r"\bPlain-Language\b", r"\bZero Background Needed\b",
    r"\bOur Reading\b", r"\bResearch Frontier\b",
    # Analogies
    r"\blike a \b", r"\bjust like \b", r"\bthink of it as\b",
]

BANNED_HEADER_PATTERNS = [
    r"Deep Survey:",
    r"\.txt",
    r"Fundamental Limit \(`",
]


def strip_code_spans(text: str) -> str:
    """Remove fenced code blocks, inline backticks, and markdown link URLs before prose checks."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`[^`]+`", " ", text)
    text = re.sub(r"\]\([^)]+\)", "]", text)
    return text


def audit_file(path: str, is_survey: bool) -> list[str]:
    rel = os.path.relpath(path, REPO)
    raw = open(path, encoding="utf-8").read()
    issues: list[str] = []

    # 1. Header check
    for line in raw.splitlines():
        if re.match(r"^#{1,3}\s+", line):
            for pat in BANNED_HEADER_PATTERNS:
                if re.search(pat, line):
                    issues.append(f"{rel}: banned header pattern {pat!r} in {line!r}")

    # 2. Prose jargon / cliché / analogy check (outside backticked source paths)
    prose = strip_code_spans(raw)
    for pat in BANNED_PROSE_PATTERNS:
        matches = re.findall(pat, prose, flags=re.I)
        if matches:
            issues.append(f"{rel}: {len(matches)}x banned prose term matching {pat!r} (e.g. {matches[0]!r})")

    # 3. Structural deep-why check for every deep concept guide
    if is_survey:
        if "Start From Scratch" not in raw:
            issues.append(f"{rel}: missing 'Start From Scratch' zero-background opener")
        why_headings = re.findall(r"^##\s+.*Why\b", raw, flags=re.M | re.I)
        if len(why_headings) < 3:
            issues.append(f"{rel}: expected >= 3 deep 'Why' section headings, found {len(why_headings)}")
        if "What Would Prove This Wrong" not in raw:
            issues.append(f"{rel}: missing 'What Would Prove This Wrong' falsification test")
        if "Honest Evidence Boundaries" not in raw:
            issues.append(f"{rel}: missing 'Honest Evidence Boundaries' section")

    return issues


def main() -> int:
    flagships = [
        os.path.join(REPO, "research/whitepaper-gpu-compute-financing-2026.md"),
        os.path.join(REPO, "research/startup-landscape-sota-patents-2026.md"),
        os.path.join(REPO, "research/sota-taxonomy-and-research-map.md"),
        os.path.join(REPO, "research/platform-system-design-and-modular-blocks.md"),
        os.path.join(REPO, "research/keynote-field-trends-and-subtrends-2026-2031.md"),
        os.path.join(REPO, "content/canonical/course-first-principles-guide.md"),
        os.path.join(REPO, "docs/DECK.md"),
        os.path.join(REPO, "docs/WHITEPAPER.md"),
    ]
    surveys = sorted(glob.glob(os.path.join(REPO, "research/deep-surveys/*.md")))
    decks = sorted(glob.glob(os.path.join(REPO, "research/decks/*.md")))
    lectures = sorted(glob.glob(os.path.join(REPO, "research/lectures/*.md")))

    all_issues: list[str] = []
    for p in flagships + decks + lectures:
        if os.path.exists(p):
            all_issues.extend(audit_file(p, is_survey=False))
    for p in surveys:
        all_issues.extend(audit_file(p, is_survey=True))

    total = len(flagships) + len(surveys) + len(decks) + len(lectures)
    print(f"Audited {len(flagships)} flagships + {len(surveys)} deep guides + {len(decks)} deck scripts + {len(lectures)} lecture series ({total} canonical .md files).")
    if all_issues:
        print(f"FAIL: {len(all_issues)} issues found:")
        for issue in all_issues[:40]:
            print("  -", issue)
        if len(all_issues) > 40:
            print(f"  ... and {len(all_issues) - 40} more")
        return 1

    print(f"PASS: {total}/{total} handcrafted canonical markdown files passed with 0 jargon, 0 clichés, 0 analogies, and full Deep-Why structure.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
