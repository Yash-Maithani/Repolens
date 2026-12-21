"""Rules through the CLI and in the JSON (SPEC.md sections 7c and 8).

tests/fixtures/rules_project breaks its own repolens.yml in three ways:
    app.controller.web     -> app.repository.orders   skips the service layer
    app.repository.orders  -> app.service.prices      goes back up
    app.service <-> app.repository                    a loop between packages
There is no loop between modules.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from helpers import FIXTURES, write_files
from repolens import cli

PROJECT = FIXTURES / "rules_project"


def run(tmp_path: Path, project: Path, *args: str) -> dict:
    target = tmp_path / "graph.json"
    assert cli.main(["scan", str(project), "-o", str(target), *args]) == 0
    return json.loads(target.read_bytes())


def test_violations_end_to_end(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data = run(tmp_path, PROJECT)
    skips = {
        "rule": "layers",
        "source_layer": "controller",
        "target_layer": "repository",
        "source": "app.controller.web",
        "target": "app.repository.orders",
        "kind": "import",
        "classification": "local",
        "evidence": {
            "file": "app/controller/web.py",
            "line": 1,
            "text": "from app.repository import orders",
        },
    }
    layer_1, layer_2, loop = data["violations"]
    assert layer_1 == skips
    assert (layer_2["source"], layer_2["target"]) == ("app.repository.orders", "app.service.prices")
    assert (loop["rule"], loop["level"]) == ("no_cycles", "packages")
    assert loop["members"] == ["app.repository", "app.service"]
    assert [(e["source"], e["target"]) for e in loop["edges"]] == [
        ("app.repository.orders", "app.service.prices"),
        ("app.service.checkout", "app.repository.orders"),
    ]
    assert data["cycles"] == []
    assert capsys.readouterr().err == ""


def test_scanning_twice_is_byte_identical(capsysbinary: pytest.CaptureFixture[bytes]) -> None:
    cli.main(["scan", str(PROJECT)])
    first = capsysbinary.readouterr().out
    cli.main(["scan", str(PROJECT)])
    assert capsysbinary.readouterr().out == first


def test_not_checked_is_null_and_no_problem_is_an_empty_list(tmp_path: Path) -> None:
    write_files(tmp_path, {"a.py": ""})
    assert run(tmp_path, tmp_path)["violations"] is None
    write_files(tmp_path, {"repolens.yml": "version: 1\nno_cycles: modules\n"})
    assert run(tmp_path, tmp_path)["violations"] == []


def test_config_option_wins_over_the_default_file(tmp_path: Path) -> None:
    write_files(tmp_path, {"other.yml": "version: 1\n"})
    assert run(tmp_path, PROJECT, "--config", str(tmp_path / "other.yml"))["violations"] == []


def test_java_same_package_use_can_break_a_layer(tmp_path: Path) -> None:
    write_files(
        tmp_path,
        {
            "shop/OrderController.java": "package shop;\nclass OrderController { OrderDao dao; }\n",
            "shop/OrderDao.java": "package shop;\nclass OrderDao {}\n",
            "repolens.yml": "version: 1\nlayers:\n"
            "  web: {modules: ['*Controller']}\n  data: {modules: ['*Dao']}\n",
        },
    )
    [violation] = run(tmp_path, tmp_path)["violations"]
    assert (violation["source_layer"], violation["target_layer"]) == ("web", "data")
    assert violation["kind"] == "same_package"


@pytest.mark.parametrize(
    ("config", "message"),
    [
        ("version: 1\nlayer: {}\n", "unknown key 'layer'"),
        ("version: 1\nlayers: {x: {modules: [a]}, y: {modules: ['*']}}\n", "module a is in more"),
    ],
)
def test_wrong_config_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], config: str, message: str
) -> None:
    write_files(tmp_path, {"a.py": "", "repolens.yml": config})
    assert cli.main(["scan", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    assert message in captured.err
    assert captured.out == ""


def test_missing_config_option_file_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["scan", str(PROJECT), "--config", str(tmp_path / "no.yml")]) == 2
    assert "cannot read it" in capsys.readouterr().err


def test_pattern_that_matches_nothing_is_a_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = "version: 1\nlayers: {web: {modules: [a, wbe.*]}}\n"
    write_files(tmp_path, {"a.py": "", "repolens.yml": config})
    assert run(tmp_path, tmp_path)["violations"] == []
    assert "layer 'web': the pattern 'wbe.*' matches no module" in capsys.readouterr().err
