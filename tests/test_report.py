"""The GitHub annotation format of `repolens check` (SPEC.md section 7d)."""

from __future__ import annotations

from pathlib import Path

import pytest

from helpers import FIXTURES, write_files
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


def test_files_that_were_not_read_are_warnings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(
        tmp_path,
        {
            "backend/repolens.yml": "version: 1\nno_cycles: modules\n",
            "backend/A,b.py": "x = 1\ndef (:\n",
        },
    )
    (tmp_path / "backend" / "Latin.java").write_bytes(b"class Latin {} // \xe9\n")
    monkeypatch.chdir(tmp_path)
    assert cli.main(["check", "backend", "--format", "github"]) == 0
    captured = capsys.readouterr()
    assert captured.out == (
        "::warning file=backend/A%2Cb.py,line=2,title=RepoLens%3A not checked::"
        "SyntaxError, so its dependencies are unknown\n"
        "::warning file=backend/Latin.java,title=RepoLens%3A not checked::"
        "UnicodeDecodeError, so its dependencies are unknown\n"
        "2 files could not be read and were not checked.\n"
        "No new violations in the files that could be read.\n"
    )
    assert captured.err == ""  # not a second time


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
