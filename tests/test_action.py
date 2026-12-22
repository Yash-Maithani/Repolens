"""The GitHub Action (action.yml, SPEC.md section 7d), run locally.

GitHub runs each `shell: bash` step as `bash --noprofile --norc -eo pipefail`
with the inputs as environment variables. These tests do the same with the
step scripts from action.yml, so the scripts that run on GitHub are the ones
tested here.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sysconfig
from pathlib import Path

import pytest
import yaml

from helpers import FIXTURES


def _bash() -> str | None:
    """Git's bash on Windows (the bash in System32 would be WSL), else the bash on PATH."""
    if os.name != "nt":
        return shutil.which("bash")
    git = shutil.which("git")
    if git is None:
        return None
    # git.exe is in Git\cmd, Git\bin or Git\<toolchain>\bin; bash.exe is in Git\bin.
    for folder in Path(git).resolve().parents:
        candidate = folder / "bin" / "bash.exe"
        if candidate.exists():
            return str(candidate)
    return None


def _run_step(step: dict, env: dict[str, str], cwd: Path, tmp_path: Path) -> int:
    """Run one step of action.yml the way GitHub runs `shell: bash`."""
    bash = _bash()
    if bash is None:
        pytest.skip("no bash to run the action's steps")
    script = tmp_path / f"{step['name']}.sh"
    script.write_bytes(step["run"].encode("utf-8"))
    path = sysconfig.get_path("scripts") + os.pathsep + os.environ.get("PATH", "")
    full_env = {**os.environ, "PATH": path, "PYTHONIOENCODING": "utf-8", **env}
    command = [bash, "--noprofile", "--norc", "-eo", "pipefail", str(script)]
    return subprocess.run(command, cwd=cwd, env=full_env, capture_output=True).returncode


def test_the_action_report_input_writes_the_file(tmp_path: Path) -> None:
    action = yaml.safe_load((Path(__file__).parent.parent / "action.yml").read_text(encoding="utf-8"))
    assert action["inputs"]["report"]["default"] == ""
    # A file with syntax newer than this Python cannot be read, so use the newest.
    assert action["inputs"]["python-version"]["default"] == "3.14"
    steps = {step["name"]: step for step in action["runs"]["steps"] if "name" in step}
    report_step = steps["Report"]
    # It runs after the check, also when the check failed, and only with the input.
    assert report_step["if"] == "${{ !cancelled() && inputs.report != '' }}"
    assert list(steps).index("Report") > list(steps).index("Check")
    assert "inputs.report" not in steps["Check"]["run"] and "REPOLENS_REPORT" not in str(steps["Check"])

    inputs = {"REPOLENS_PATH": "rules_project", "REPOLENS_CONFIG": "", "REPOLENS_BASELINE": "", "REPOLENS_EXCLUDE": ""}
    out = tmp_path / "out" / "report.html"
    out.parent.mkdir()
    # The check result is the same as in Phase 5: rules_project has new violations.
    assert _run_step(steps["Check"], inputs, FIXTURES, tmp_path) == 1
    assert _run_step(report_step, {**inputs, "REPOLENS_REPORT": str(out)}, FIXTURES, tmp_path) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("<!DOCTYPE html>") and text.endswith("</html>\n")
    data = json.loads(text.split('<script type="application/json" id="report-data">')[1].split("</script>")[0])
    assert data["violation_status"] == ["new", "new", "new"]
