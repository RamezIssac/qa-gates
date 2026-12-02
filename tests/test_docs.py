"""Docs language: prohibitions and em dashes on touched prose lines, EN/AR twins with the same headings."""

from qa_gates.docs import heading_count, prose_lines, twin

EM_DASH = "\u2014"


def test_prohibitions_on_touched_prose_lines_only(repo):
    repo.write(".qa-gates.toml", 'enable = ["QA801"]\n')
    repo.write("guide.md", "# Guide\n\nYou never edit this by hand.\n")
    repo.commit()
    page = (
        "# Guide\n\nYou never edit this by hand.\n"
        "Don't press Save twice.\n"
        "The importer does not change prices.\n"
        "Run `rm -rf --never` in a shell.\n"
        "```sh\n# do not run this twice\n```\n"
        "Quoted data: never <!-- noqa: QA801 -->\n"
        "اترك الخانة فارغة ولا تُدخلها يدويًا أبدًا.\n"
    )
    repo.write("guide.md", page)
    code, out = repo.run("docs", "guide.md")
    assert code == 1
    assert 'guide.md:4: QA801 prohibition "Don\'t": state what the product does, or write "Note: do X' in out
    assert 'guide.md:11: QA801 prohibition "أبدا"' in out
    assert out.count("QA801") == 2
    repo.write(".qa-gates.toml", "")
    assert repo.run("docs", "guide.md") == (0, "")


def test_em_dash_in_docs_pages_only_when_enabled(repo):
    repo.write("docs/index.rst", "Title\n=====\n\nPlain text.\n")
    repo.commit()
    repo.write("docs/index.rst", f"Title\n=====\n\nPlain text {EM_DASH} with a dash.\n")
    assert repo.run("docs", "docs/index.rst") == (0, "")
    repo.write("pyproject.toml", '[tool.qa-gates]\nenable = ["QA402"]\n')
    code, out = repo.run("docs", "docs/index.rst")
    assert code == 1 and "docs/index.rst:4: QA402" in out


def test_code_blocks_per_format():
    rst = ["Intro::", "", "    never mind", "Back to prose.", ".. code-block:: python", "", "    # don't", "Done", "Title", "~~~~~", "Text"]
    assert [number for number, _line in prose_lines(rst, ".rst")] == [1, 4, 5, 8, 9, 10, 11]
    markdown = ["Text", "~~~", "never", "~~~", "```python", "# don't", "```", "Intro::", "    indented"]
    assert [number for number, _line in prose_lines(markdown, ".md")] == [1, 8, 9]


def test_heading_count_reads_markdown_and_rst():
    assert heading_count(["# One", "text", "## Two", "```", "# not a heading", "```", "Three", "-----", "", "---"], ".md") == 3
    assert heading_count(["Title", "=====", "", "Section", "~~~~~~~", "body"], ".rst") == 2


def test_twin_paths(repo):
    repo.write("docs/guide/costing.md", "# Costing\n")
    repo.write("docs/ar/guide/costing.md", "# التكلفة\n")
    assert str(twin("docs/guide/costing.md")) == "docs/ar/guide/costing.md"
    assert str(twin("docs/ar/guide/costing.md")) == "docs/guide/costing.md"
    assert twin("README.md") is None


def test_parity_flags_a_missing_twin_and_a_heading_mismatch(repo):
    repo.write("docs/ar/orders.md", "# الأوامر\n\n## الإكمال\n")
    repo.write("docs/orders.md", "# Orders\n\n## Completing\n")
    repo.commit()
    assert repo.run("docs", "docs/orders.md", "docs/ar/orders.md") == (0, "")
    repo.write("docs/orders.md", "# Orders\n\n## Completing\n\n## Cancelling\n")
    repo.write("docs/costing.md", "# Costing\n")
    code, out = repo.run("docs", "docs/orders.md", "docs/costing.md")
    assert code == 1
    assert "docs/orders.md:1: QA802 3 headings, its twin docs/ar/orders.md has 2" in out
    assert "docs/costing.md:1: QA802 twin page docs/ar/costing.md is missing" in out
