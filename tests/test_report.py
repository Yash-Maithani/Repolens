"""The GitHub annotation format of `repolens check` (SPEC.md section 7d)."""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import FIXTURES
from repolens import cli
from repolens.baseline import Comparison
from repolens.model import Edge, EdgeKind, Evidence, ImportClass, LayerViolation
from repolens.report import format_github, github_prefix


def test_check_with_github_format(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # GitHub needs paths from the repository root, here the fixtures folder.
    monkeypatch.chdir(FIXTURES)
    assert cli.main(["check", "rules_project", "--format", "github"]) == 1
    assert capsys.readouterr().out == (
        "::error file=rules_project/app/controller/web.py,line=1,title=RepoLens%3A layers::"
        "layer 'controller' may not use layer 'repository': app.controller.web -> app.repository.orders\n"
        "::error file=rules_project/app/repository/orders.py,line=3,title=RepoLens%3A layers::"
        "layer 'repository' may not use layer 'service': app.repository.orders -> app.service.prices\n"
        "::error file=rules_project/app/repository/orders.py,line=3,title=RepoLens%3A no_cycles::"
        "part of a loop between packages app.repository, app.service: "
        "app.repository.orders -> app.service.prices\n"
        "::error file=rules_project/app/service/checkout.py,line=1,title=RepoLens%3A no_cycles::"
        "part of a loop between packages app.repository, app.service: "
        "app.service.checkout -> app.repository.orders\n"
        "3 new violations.\n"
    )


def test_special_characters_are_escaped() -> None:
    edge = Edge(
        "a%b", "c", EdgeKind.SAME_PACKAGE, ImportClass.LOCAL, Evidence("x,y:z.java", 2, "")
    )
    comparison = Comparison([LayerViolation(edge, "l\n1", "l2")], [], [])
    first = format_github(comparison, baseline_used=False).splitlines()[0]
    assert first == (
        "::error file=x%2Cy%3Az.java,line=2,title=RepoLens%3A layers::"
        "layer 'l%0A1' may not use layer 'l2': a%25b -> c [same_package]"
    )


def test_github_prefix(tmp_path: Path) -> None:
    (tmp_path / "backend").mkdir()
    assert github_prefix(tmp_path, tmp_path) == ""
    assert github_prefix(tmp_path / "backend", tmp_path) == "backend/"
    assert github_prefix(tmp_path, tmp_path / "backend") == ""  # outside: keep the paths
