"""Exercise the documentation gate without network access or anchor claims."""

from pathlib import Path

from scripts.check_docs import check_file, link_targets, markdown_files


def test_local_links_accept_relative_paths_and_encoded_spaces(tmp_path):
    guide = tmp_path / "docs"
    guide.mkdir()
    (tmp_path / "with space.md").write_text("# Section\n", encoding="utf-8")
    source = guide / "index.md"
    source.write_text("[Guide](../with%20space.md#section)\n", encoding="utf-8")
    assert check_file(source, tmp_path) == []


def test_broken_and_escaping_links_are_reported_with_source_lines(tmp_path):
    source = tmp_path / "index.md"
    source.write_text(
        "# Index\n[Missing](absent.md)\n[Outside](../outside.md)\n",
        encoding="utf-8",
    )
    issues = check_file(source, tmp_path)
    assert [(issue.line, issue.reason) for issue in issues] == [
        (2, "local destination does not exist"),
        (3, "local link leaves the repository"),
    ]


def test_code_external_urls_and_anchor_only_links_need_no_file(tmp_path):
    source = tmp_path / "index.md"
    source.write_text(
        "[External](https://example.invalid/guide)\n[Anchor](#missing-anchor)\n"
        "`[Sample](missing.md)`\n```markdown\n[Example](missing.md)\n```\n"
        "~~~~markdown\n[Another](missing.md)\n~~~~\n",
        encoding="utf-8",
    )
    assert check_file(source, tmp_path) == []


def test_reference_definitions_and_image_destinations_are_checked(tmp_path):
    source = tmp_path / "index.md"
    source.write_text(
        '[reference]: missing.md "A title"\n![Image](absent.png)\n',
        encoding="utf-8",
    )
    assert [issue.target for issue in check_file(source, tmp_path)] == [
        "missing.md", "absent.png",
    ]
    assert list(link_targets("[Guide](<with space.md>)")) == [(1, "with space.md")]


def test_collector_omits_generated_and_local_runtime_directories(tmp_path):
    source = tmp_path / "README.md"
    source.write_text("# Readme\n", encoding="utf-8")
    for name in (".git", ".venv", ".aag", "dist", "build"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "ignored.md").write_text("[broken](absent.md)", encoding="utf-8")
    assert markdown_files(tmp_path) == [source]


def test_repository_documentation_has_no_broken_local_file_links():
    root = Path(__file__).resolve().parents[2]
    issues = [issue for source in markdown_files(root) for issue in check_file(source, root)]
    assert not issues, "\n".join(
        f"{issue.source.relative_to(root)}:{issue.line}: {issue.target}: {issue.reason}"
        for issue in issues
    )
