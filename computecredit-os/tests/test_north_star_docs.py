from tools.check_north_star_docs import _heading_slugs, broken_links


def test_heading_slug_generation_matches_common_github_anchors():
    slugs = _heading_slugs(
        "# North Star\n## Production Controls\n## Production Controls\n## `KMS` & MFA\n"
    )
    assert slugs == {"north-star", "production-controls", "production-controls-1", "kms-mfa"}


def test_local_markdown_link_check_reports_missing_paths_and_fragments(tmp_path):
    docs = tmp_path / "platform-north-star"
    docs.mkdir()
    (docs / "guide.md").write_text(
        "# Guide\n\n[good](review.md#accepted-evidence) [bad](missing.md) "
        "[bad anchor](review.md#not-a-section) [external](https://example.test/a.md)\n",
        encoding="utf-8",
    )
    (docs / "review.md").write_text("# Review\n## Accepted Evidence\n", encoding="utf-8")

    failures = broken_links(docs)

    assert failures == [
        {"source": "guide.md", "target": "missing.md", "reason": "missing_path"},
        {"source": "guide.md", "target": "review.md#not-a-section", "reason": "missing_fragment"},
    ]


def test_local_markdown_link_check_ignores_links_in_fenced_code(tmp_path):
    docs = tmp_path / "platform-north-star"
    docs.mkdir()
    (docs / "guide.md").write_text(
        "# Guide\n\n```markdown\n[example](missing.md)\n```\n",
        encoding="utf-8",
    )

    assert broken_links(docs) == []
