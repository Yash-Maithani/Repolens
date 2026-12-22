"""The release workflow runs only for a published release (SPEC.md section 7g)."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).parent.parent


def test_release_workflow_runs_only_for_a_published_release_and_uses_no_token() -> None:
    text = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)
    assert workflow[True] == {"release": {"types": ["published"]}}  # YAML reads the key on as true
    assert "secrets." not in text and "password:" not in text
    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    assert jobs["publish"]["permissions"] == {"id-token": "write"}
    assert jobs["publish"]["environment"] == "pypi"
    assert "permissions" not in jobs["build"]


def test_action_has_marketplace_branding() -> None:
    action = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
    assert action["name"] == "RepoLens check"
    assert action["branding"] == {"icon": "layers", "color": "blue"}
