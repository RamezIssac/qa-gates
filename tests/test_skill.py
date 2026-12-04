"""The qa-checklist skill: frontmatter a harness can load, a length an agent reads in one pass, one section per built-in step."""

import re
from pathlib import Path

import yaml

from qa_gates.config import BUILTIN_STEPS

SKILL = Path(__file__).parent.parent / "skills" / "qa-checklist" / "SKILL.md"


def test_frontmatter_names_the_skill_and_its_triggers():
    _, frontmatter, body = SKILL.read_text().split("---\n", 2)
    meta = yaml.safe_load(frontmatter)
    assert meta["name"] == SKILL.parent.name
    assert "before pushing" in meta["description"]
    assert body.lstrip().startswith("# QA checklist")


def test_skill_stays_under_150_lines():
    assert len(SKILL.read_text().splitlines()) <= 150


def test_skill_has_one_section_per_built_in_step_in_order():
    sections = re.findall(r"^## \d+\. (\S+)$", SKILL.read_text(), re.MULTILINE)
    assert sections == list(BUILTIN_STEPS)
