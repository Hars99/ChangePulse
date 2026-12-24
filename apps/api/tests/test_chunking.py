"""Deterministic source-aware chunking behavior."""

from packages.rag.core import chunk_source_text


def test_short_release_and_issue_records_remain_whole() -> None:
    """Brief GitHub records preserve their complete local context and stable record locator."""

    release = chunk_source_text("Breaking change applies to parameters.", "github_release", 40, 5)
    issue = chunk_source_text("This issue explains the regression.", "github_issue", 40, 5)
    pull = chunk_source_text(
        "The pull request records a documented change.", "github_pull_request", 40, 5
    )

    assert [(part.text, part.locator) for part in release] == [
        ("Breaking change applies to parameters.", "record")
    ]
    assert issue[0].locator == "record"
    assert pull[0].locator == "record"


def test_documentation_chunks_follow_headings_with_stable_locators() -> None:
    """Official docs retain heading boundaries before any long-section split is needed."""

    chunks = chunk_source_text(
        "# Install\nUse pip.\n## Upgrade\nRead notes.", "official_documentation", 40, 5
    )

    assert [chunk.locator for chunk in chunks] == ["heading:install", "heading:upgrade"]
    assert chunks[0].text.startswith("# Install")
