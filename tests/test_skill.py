"""The qa-checklist skill: frontmatter a harness can load, and a length an agent reads in one pass."""

from pathlib import Path

import yaml

SKILL = Path(__file__).parent.parent / "skills" / "qa-checklist" / "SKILL.md"


def test_frontmatter_names_the_skill_and_its_triggers():
    _, frontmatter, body = SKILL.read_text().split("---\n", 2)
    meta = yaml.safe_load(frontmatter)
    assert meta["name"] == SKILL.parent.name
    assert "before pushing" in meta["description"]
    assert body.lstrip().startswith("# QA checklist")


def test_skill_stays_under_150_lines():
    assert len(SKILL.read_text().splitlines()) <= 150
