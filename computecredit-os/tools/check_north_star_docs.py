#!/usr/bin/env python3
"""Check local Markdown links and heading fragments in platform-north-star."""

from __future__ import annotations

import html
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DOCS_ROOT = REPOSITORY_ROOT / "platform-north-star"
LINK_PATTERN = re.compile(
    r"(?<!!)\[[^\]]*\]\(\s*(<[^>]*>|[^)\s]+)(?:\s+[^)]*)?\)"
)
FENCED_CODE_PATTERN = re.compile(r"(?ms)^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$")
HEADING_PATTERN = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$", re.MULTILINE)
HTML_ANCHOR_PATTERN = re.compile(r"\b(?:id|name)\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)


def _heading_slugs(markdown: str) -> set[str]:
    slugs: set[str] = set()
    counts: dict[str, int] = {}
    for heading in HEADING_PATTERN.findall(markdown):
        text = html.unescape(heading)
        text = re.sub(r"<[^>]+>", "", text)
        text = re.sub(r"!?\[([^\]]+)\]\([^)]+\)", r"\1", text)
        text = re.sub(r"[`*_~]", "", text)
        base = re.sub(r"[^\w -]", "", text.lower(), flags=re.UNICODE)
        base = re.sub(r"[ -]+", "-", base).strip("-")
        duplicate = counts.get(base, 0)
        counts[base] = duplicate + 1
        slugs.add(base if duplicate == 0 else f"{base}-{duplicate}")
    slugs.update(HTML_ANCHOR_PATTERN.findall(markdown))
    return slugs


def broken_links(docs_root: Path = DOCS_ROOT) -> list[dict[str, str]]:
    failures: list[dict[str, str]] = []
    for source in sorted(docs_root.rglob("*.md")):
        if not source.is_file():
            continue
        markdown = source.read_text(encoding="utf-8")
        content = FENCED_CODE_PATTERN.sub("", markdown)
        for match in LINK_PATTERN.finditer(content):
            raw_target = match.group(1)
            target = raw_target[1:-1] if raw_target.startswith("<") else raw_target
            target = html.unescape(target).strip("\"'")
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc:
                continue
            relative_path = unquote(parsed.path)
            destination = (source.parent / relative_path).resolve() if relative_path else source
            fragment = unquote(parsed.fragment)
            try:
                source_label = str(source.relative_to(REPOSITORY_ROOT))
            except ValueError:
                source_label = source.name
            if not destination.exists():
                failures.append(
                    {"source": source_label, "target": target, "reason": "missing_path"}
                )
                continue
            if fragment and destination.is_file() and destination.suffix.lower() == ".md":
                destination_markdown = destination.read_text(encoding="utf-8")
                if fragment not in _heading_slugs(destination_markdown):
                    failures.append(
                        {"source": source_label, "target": target, "reason": "missing_fragment"}
                    )
    return failures


def main() -> int:
    failures = broken_links()
    if failures:
        print(json.dumps({"status": "BROKEN_LINKS", "count": len(failures), "links": failures}, indent=2))
        return 1
    count = sum(1 for _path in DOCS_ROOT.rglob("*.md"))
    print(json.dumps({"status": "OK", "markdown_files": count, "checked_root": str(DOCS_ROOT)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
