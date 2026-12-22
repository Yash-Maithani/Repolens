"""`repolens check` and `repolens baseline update` (SPEC.md section 7d).

tests/fixtures/rules_project has three violations of its own repolens.yml:
two layer violations and one loop between packages (see test_rules_cli.py).
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from helpers import FIXTURES, write_files
from repolens import cli

PROJECT = FIXTURES / "rules_project"

ALL_THREE = """\
app/controller/web.py:1: layers: app.controller.web (controller) -> app.repository.orders (repository)
app/repository/orders.py:3: layers: app.repository.orders (repository) -> app.service.prices (service)
no_cycles: loop between packages app.repository, app.service
  app/repository/orders.py:3: app.repository.orders -> app.service.prices
  app/service/checkout.py:1: app.service.checkout -> app.repository.orders
3 new violations.
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A copy of rules_project that a test may change."""
    copy = tmp_path / "project"
    shutil.copytree(PROJECT, copy)
    return copy


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str]:
    code = cli.main(list(args))
    return code, capsys.readouterr().out


def test_check_without_baseline(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(capsys, "check", str(PROJECT)) == (1, ALL_THREE)


def test_baseline_update_then_check_passes(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out = run(capsys, "baseline", "update", str(project))
    assert (code, out) == (0, f"Wrote 4 fingerprints to {project / 'repolens-baseline.json'}.\n")
    data = json.loads((project / "repolens-baseline.json").read_bytes())
    assert data["version"] == 1
    assert [(f["rule"], f["source"], f["target"]) for f in data["fingerprints"]] == [
        ("layers", "app.controller.web", "app.repository.orders"),
        ("layers", "app.repository.orders", "app.service.prices"),
        ("no_cycles", "app.repository.orders", "app.service.prices"),
        ("no_cycles", "app.service.checkout", "app.repository.orders"),
    ]
    assert run(capsys, "check", str(project)) == (0, "No new violations, 3 known from the baseline.\n")


def test_only_new_violations_fail(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(capsys, "baseline", "update", str(project))
    web = project / "app" / "controller" / "web.py"
    # Moving lines does not matter: fingerprints have no line numbers.
    web.write_text("\n\n" + web.read_text() + "from app.repository import more\n")
    (project / "app" / "repository" / "more.py").write_text("")
    code, out = run(capsys, "check", str(project))
    assert code == 1
    assert out == (
        "app/controller/web.py:5: layers: app.controller.web (controller) -> "
        "app.repository.more (repository)\n"
        "1 new violation, 3 known from the baseline.\n"
    )


def test_fixed_violations_give_a_note_but_pass(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(capsys, "baseline", "update", str(project))
    (project / "app" / "controller" / "web.py").write_text("from app.service import checkout\n")
    code, out = run(capsys, "check", str(project))
    assert code == 0
    assert out == (
        "No new violations, 2 known from the baseline.\n"
        "Note: 1 baseline entry is no longer found. Run `repolens baseline update` to remove it.\n"
    )


def test_baseline_option(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    accepted = tmp_path / "accepted.json"
    assert run(capsys, "baseline", "update", str(PROJECT), "--baseline", str(accepted))[0] == 0
    assert run(capsys, "check", str(PROJECT), "--baseline", str(accepted))[0] == 0


def test_baseline_update_is_byte_identical(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    accepted = tmp_path / "accepted.json"
    run(capsys, "baseline", "update", str(PROJECT), "--baseline", str(accepted))
    first = accepted.read_bytes()
    run(capsys, "baseline", "update", str(PROJECT), "--baseline", str(accepted))
    assert accepted.read_bytes() == first
    assert b"\r" not in first


def test_no_violations(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_files(tmp_path, {"a.py": "", "repolens.yml": "version: 1\nno_cycles: modules\n"})
    assert run(capsys, "check", str(tmp_path)) == (0, "No new violations.\n")


@pytest.mark.parametrize("command", [["check"], ["baseline", "update"]])
def test_no_config_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: list[str]
) -> None:
    write_files(tmp_path, {"a.py": ""})
    assert cli.main([*command, str(tmp_path)]) == 2
    assert "no rules to check" in capsys.readouterr().err


def test_missing_baseline_option_file_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["check", str(PROJECT), "--baseline", str(tmp_path / "no.json")]) == 2
    assert "cannot read it" in capsys.readouterr().err


def test_broken_baseline_exits_2(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (project / "repolens-baseline.json").write_text('{"version": 1}')
    assert cli.main(["check", str(project)]) == 2
    captured = capsys.readouterr()
    assert "repolens-baseline.json: the file must be an object" in captured.err
    assert captured.out == ""


def test_baseline_update_checks_the_folder_first(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "missing-folder" / "b.json"
    assert cli.main(["baseline", "update", str(PROJECT), "--baseline", str(target)]) == 2
    assert "folder does not exist" in capsys.readouterr().err


def test_baseline_without_subcommand_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["baseline"]) == 2


def test_syntax_errors_do_not_fail_the_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Projects can contain broken files on purpose, for example as test data.
    write_files(tmp_path, {"a.py": "def (:\n", "repolens.yml": "version: 1\n"})
    code, out = run(capsys, "check", str(tmp_path))
    assert code == 0
    assert out == "No new violations in the files that could be read.\n"


BROKEN = {
    "repolens.yml": (
        "version: 1\n"
        "layers:\n"
        '  web: {modules: ["web.*"]}\n'
        '  data: {modules: ["data.*"]}\n'
    ),
    # Breaks the rule, but nobody can know: the file does not parse.
    "web/page.py": "import data.store\ndef (:\n",
    "web/__init__.py": "",
    "data/__init__.py": "",
    "data/store.py": "",
}


@pytest.mark.parametrize("command", [["check"], ["baseline", "update"]])
def test_a_file_that_was_not_read_gives_a_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: list[str]
) -> None:
    write_files(tmp_path, BROKEN)
    assert cli.main([*command, str(tmp_path)]) == 0
    captured = capsys.readouterr()
    assert captured.err == (
        "repolens: warning: web/page.py:2: SyntaxError, so its dependencies are unknown\n"
        "repolens: warning: 1 file could not be read and was not checked.\n"
    )
    assert "warning" not in captured.out


def test_every_kind_of_unread_file_is_listed_in_order(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(
        tmp_path,
        BROKEN
        | {
            "one/shop/Order.java": "package shop;\nclass Order {}\n",
            "two/shop/Order.java": "package shop;\nclass Order {}\n",
            "shop/Bad.java": "package shop;\nclass Bad {\n  int = ;\n}\n",
        },
    )
    (tmp_path / "data" / "Latin.java").write_bytes(b"class Latin {} // \xe9\n")
    assert cli.main(["check", str(tmp_path)]) == 0
    lines = capsys.readouterr().err.splitlines()
    assert [line.split(": ")[2:] for line in lines[:-1]] == [
        ["data/Latin.java", "UnicodeDecodeError, so its dependencies are unknown"],
        ["shop/Bad.java:3", "SyntaxError, so its dependencies are unknown"],
        ["two/shop/Order.java", "DuplicateModule, so its dependencies are unknown"],
        ["web/page.py:2", "SyntaxError, so its dependencies are unknown"],
    ]
    assert lines[-1] == "repolens: warning: 4 files could not be read and were not checked."


def test_violations_still_fail_next_to_an_unread_file(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project / "broken.py").write_text("def (:\n")
    code, out = run(capsys, "check", str(project))
    assert code == 1
    assert out == ALL_THREE.replace(
        "3 new violations.", "3 new violations in the files that could be read."
    )


def test_an_unread_file_does_not_look_like_a_fixed_violation(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run(capsys, "baseline", "update", str(project))
    with (project / "app" / "controller" / "web.py").open("a") as handle:
        handle.write("def (:\n")
    code, out = run(capsys, "check", str(project))
    assert code == 0
    assert out == (
        "No new violations in the files that could be read, 2 known from the baseline.\n"
        "Note: 1 baseline entry is no longer found. It may belong to a file that could not be "
        "read, so fix those files before you run `repolens baseline update`.\n"
    )


def test_no_warning_when_every_file_was_read(capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["check", str(PROJECT)])
    assert capsys.readouterr().err == ""
