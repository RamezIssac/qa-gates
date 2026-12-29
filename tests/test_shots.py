"""`qa-gates shots` end to end on a local page in Chromium; skipped when Chromium is not installed."""

import json
import tempfile

import pytest

LIST = """
[shots]
serve = "python -m http.server {port} --bind 127.0.0.1"
widths = [400]
pages = ["/index.html", {path = "/index.html", name = "clicked", click = ["#go"]}, "/broken.html"]
"""
INDEX = '<html><body><h1 id="title">{}</h1><button id="go" onclick="this.textContent=\'done\'">go</button></body></html>\n'
BROKEN = '<html><body><img src="/missing.png"><div style="width:900px">wide</div><script>throw new Error("boom")</script></body></html>\n'


@pytest.fixture(scope="module")
def chromium():
    """Skip the module when playwright's Chromium cannot start."""
    sync_api = pytest.importorskip("playwright.sync_api")
    try:
        with sync_api.sync_playwright() as playwright:
            playwright.chromium.launch().close()
    except Exception as error:  # the browser download is missing in CI
        pytest.skip(f"Chromium does not start: {error}")


def test_shots_compares_old_and_new_and_cleans_up(repo, chromium, tmp_path, monkeypatch):
    """The changed page is found and framed, a click reaches its screen, old problems are marked, nothing is left behind."""
    repo.write("index.html", INDEX.format("Old title"))
    repo.write("broken.html", BROKEN)
    repo.commit()
    repo.write("index.html", INDEX.format("New title, longer"))
    repo.write(".qa-gates.toml", LIST)
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    code, out = repo.run("shots", "--base", "HEAD", "--output", "out")
    assert code == 0
    assert "qa-gates shots: 3 screens" in out and "changed 2: /index.html at 400 px, clicked at 400 px" in out
    record = json.loads((repo.root / "out" / "shots.json").read_text(encoding="utf-8"))
    states = {screen["name"]: screen for screen in record["screens"]}
    assert {name: screen["state"] for name, screen in states.items()} == {"/index.html": "changed", "clicked": "changed", "/broken.html": "unchanged"}
    assert len(states["/index.html"]["frames"]) == 1
    assert [(problem["kind"], problem["new"]) for problem in states["/broken.html"]["problems"]] == [
        ("script error", False), ("failed request", False), ("sideways scrolling", False)]
    assert states["/broken.html"]["problems"][1]["detail"] == "404 /missing.png"
    assert (repo.root / "out" / "sheet.png").exists() and "## Proof" in (repo.root / "out" / "proof.md").read_text(encoding="utf-8")
    assert list((tmp_path / "tmp").iterdir()) == []
    assert repo.git("worktree", "list").count("\n") == 1
