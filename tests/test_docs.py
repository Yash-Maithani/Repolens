"""What the documents show is valid: the install command and the rules files."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from repolens.config import parse_config

ROOT = Path(__file__).parent.parent


def test_the_readme_installs_the_package_under_its_real_name() -> None:
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    name = re.search(r'^name = "(.+)"$', project, re.M)
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert name and re.findall(r"^pip install (.+)$", readme, re.M) == [name[1]]


@pytest.mark.parametrize("name", ["README.md", "docs/usage.md", "docs/real-world-results.md"])
def test_rules_files_in_the_documents_are_valid(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    examples = [b for b in re.findall(r"```yaml\n(.*?)```", text, re.S) if b.startswith("version:")]
    assert examples
    for example in examples:
        assert parse_config(example).layers
