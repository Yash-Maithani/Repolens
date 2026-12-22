"""The rules files shown in the documents are valid."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from repolens.config import parse_config

ROOT = Path(__file__).parent.parent


@pytest.mark.parametrize("name", ["README.md", "docs/usage.md", "docs/real-world-results.md"])
def test_rules_files_in_the_documents_are_valid(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    examples = [b for b in re.findall(r"```yaml\n(.*?)```", text, re.S) if b.startswith("version:")]
    assert examples
    for example in examples:
        assert parse_config(example).layers
