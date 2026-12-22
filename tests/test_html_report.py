"""The HTML report: `repolens report` (SPEC.md section 7e).

tests/test_report.py already holds the GitHub annotation tests of Phase 5,
so the HTML report has its own file.
"""

from __future__ import annotations

import html
import json
import re
import shutil
import time
from html.parser import HTMLParser
from pathlib import Path

import pytest

from helpers import FIXTURES, write_files
from repolens import cli
from repolens.graph import find_cycles
from repolens.html_report import MAX_PACKAGES, render_report
from repolens.model import Edge, EdgeKind, Evidence, ImportClass, Module, ScanResult

RULES = FIXTURES / "rules_project"
PAYLOAD = "</script><script>alert(1)</script>"
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class Page(HTMLParser):
    """Reads a report and records every element, every script and every nesting mistake."""

    def __init__(self, text: str) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[tuple[str, dict[str, str | None]]] = []
        self.scripts: list[tuple[dict[str, str | None], str]] = []
        self.problems: list[str] = []
        self._open: list[str] = []
        self._script: tuple[dict[str, str | None], list[str]] | None = None
        self.feed(text)
        self.close()
        if self._open:
            self.problems.append(f"never closed: {self._open}")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.elements.append((tag, dict(attrs)))
        if tag not in VOID:
            self._open.append(tag)
        if tag == "script":
            self._script = (dict(attrs), [])

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.elements.append((tag, dict(attrs)))  # <path ... /> inside the SVG

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID or not self._open or self._open[-1] != tag:
            self.problems.append(f"unexpected </{tag}> while open: {self._open[-3:]}")
            return
        self._open.pop()
        if tag == "script" and self._script is not None:
            self.scripts.append((self._script[0], "".join(self._script[1])))
            self._script = None

    def handle_data(self, data: str) -> None:
        if self._script is not None:
            self._script[1].append(data)

    def data(self) -> dict:
        [text] = [text for attrs, text in self.scripts if attrs.get("type") == "application/json"]
        return json.loads(text)

    def find(self, tag: str, **attrs: str) -> list[dict[str, str | None]]:
        return [
            a for t, a in self.elements if t == tag and all(a.get(k) == v for k, v in attrs.items())
        ]


def report(
    tmp_path: Path, folder: Path, *args: str, name: str = "report.html"
) -> tuple[int, str]:
    out = tmp_path / name
    code = cli.main(["report", str(folder), "-o", str(out), *args])
    return code, out.read_text(encoding="utf-8") if out.exists() else ""


def rules_without_config(tmp_path: Path) -> Path:
    copy = tmp_path / "project"
    shutil.copytree(RULES, copy, ignore=shutil.ignore_patterns("repolens.yml", "__pycache__"))
    return copy


def table_rows(page_text: str, table_id: str) -> list[str]:
    table = re.search(rf'<table id="{table_id}".*?</table>', page_text, re.S)
    assert table is not None
    return re.findall(r"<tr>(.*?)</tr>", table.group(0).split("<tbody>", 1)[1], re.S)


def synthetic(packages: int, per_package: int) -> ScanResult:
    """A project held in memory: `packages` Python packages of `per_package` modules.

    Package p uses package (p - 1) // 2, so the map is a tree a few rows deep,
    packages 0 and 1 use each other (a loop), and the modules of a package
    form a ring (a cycle of modules).
    """
    modules: list[Module] = []
    edges: list[Edge] = []

    def edge(source: str, target: str, path: str, line: int, cls: ImportClass) -> Edge:
        return Edge(source, target, EdgeKind.IMPORT, cls, Evidence(path, line, f"import {target}"))

    for p in range(packages):
        for m in range(per_package):
            module_id, path = f"pkg{p:04d}.m{m:02d}", f"pkg{p:04d}/m{m:02d}.py"
            modules.append(Module(module_id, "python", path))
            edges.append(edge(module_id, "os", path, 1, ImportClass.STDLIB))
            if p > 0:
                target = f"pkg{(p - 1) // 2:04d}.m{m:02d}"
                edges.append(edge(module_id, target, path, 2, ImportClass.LOCAL))
            if per_package > 1:
                ring = f"pkg{p:04d}.m{(m + 1) % per_package:02d}"
                edges.append(edge(module_id, ring, path, 3, ImportClass.LOCAL))
    if packages > 1:
        edges.append(edge("pkg0000.m00", "pkg0001.m00", "pkg0000/m00.py", 4, ImportClass.LOCAL))
    return ScanResult(
        language_roots={"python": ["."]}, modules=modules, edges=edges, cycles=find_cycles(edges)
    )


# --- determinism and safety ------------------------------------------------


def test_two_runs_give_identical_bytes(tmp_path: Path) -> None:
    assert report(tmp_path, RULES, name="a.html")[0] == 0
    assert report(tmp_path, RULES, name="b.html")[0] == 0
    first, second = (tmp_path / "a.html").read_bytes(), (tmp_path / "b.html").read_bytes()
    assert first == second
    assert b"\r\n" not in first


def test_the_example_report_is_up_to_date(tmp_path: Path) -> None:
    # docs/example-report.html shows people a real report. Regenerate it with
    # repolens report tests/fixtures/rules_project -o docs/example-report.html
    assert report(tmp_path, RULES)[0] == 0
    example = Path(__file__).parent.parent / "docs" / "example-report.html"
    assert (tmp_path / "report.html").read_bytes() == example.read_bytes()


def test_no_external_urls(tmp_path: Path) -> None:
    code, text = report(tmp_path, RULES)
    assert code == 0
    page = Page(text)
    for tag, attrs in page.elements:
        for name in ("src", "href", "xlink:href", "srcset", "action", "formaction", "poster", "data"):
            value = (attrs.get(name) or "").lower()
            assert "http:" not in value and "https:" not in value and "//" not in value, (tag, attrs)
    # Every url(...) in the page points inside it, for example url(#arrow).
    assert re.findall(r"url\(([^)]*)\)", text)
    assert all(target.startswith("#") for target in re.findall(r"url\(([^)]*)\)", text))
    assert "http://" not in text and "https://" not in text
    assert "@import" not in text and 'rel="stylesheet"' not in text
    # And the browser is told to refuse every request anyway.
    [policy] = page.find("meta", **{"http-equiv": "Content-Security-Policy"})
    assert str(policy["content"]).startswith("default-src 'none';")


def test_code_text_cannot_break_out_of_the_page(tmp_path: Path) -> None:
    write_files(
        tmp_path / "project",
        {
            "app/__init__.py": "",
            # A literal dynamic import (an edge in the JSON) and a non-literal
            # one (an Observation, shown in the Problems table).
            "app/evil.py": (
                "import importlib\n"
                f'__import__("{PAYLOAD}")\n'
                f'importlib.import_module(prefix + "{PAYLOAD}")\n'
            ),
        },
    )
    code, text = report(tmp_path, tmp_path / "project")
    assert code == 0
    page = Page(text)
    assert page.problems == []
    # Exactly the two script elements of the template: the payload did not add one.
    assert [attrs.get("type") for attrs, _ in page.scripts] == ["application/json", None]
    json_text = page.scripts[0][1]
    assert "<" not in json_text and ">" not in json_text and "&" not in json_text
    data = page.data()
    assert [e["target"] for e in data["scan"]["edges"] if e["kind"] == "dynamic"] == [PAYLOAD]
    assert PAYLOAD in data["scan"]["observations"][0]["text"]
    # In the HTML, the payload only appears escaped.
    assert "<script>alert(1)" not in text
    assert "&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;" in text


def test_page_parses_without_errors(tmp_path: Path) -> None:
    for folder in (RULES, FIXTURES / "cycle_project", FIXTURES / "imports_project", FIXTURES / "java_project"):
        code, text = report(tmp_path, folder)
        assert code == 0
        assert Page(text).problems == [], folder.name


def test_embedded_json_matches_the_scan(tmp_path: Path) -> None:
    for folder in (RULES, FIXTURES / "cycle_project", FIXTURES / "java_project"):
        assert cli.main(["scan", str(folder), "-o", str(tmp_path / "scan.json")]) == 0
        scan = json.loads((tmp_path / "scan.json").read_text(encoding="utf-8"))
        code, text = report(tmp_path, folder)
        assert code == 0
        data = Page(text).data()
        assert data["scan"] == scan
        assert data["scan"]["modules"] and data["scan"]["edges"]
    assert data["scan"]["cycles"] != []  # java_project has a cycle, so cycles were compared


# --- content ---------------------------------------------------------------


def test_without_config_there_are_no_violation_sections(tmp_path: Path) -> None:
    code, text = report(tmp_path, rules_without_config(tmp_path))
    assert code == 0
    assert 'id="violations"' not in text and 'href="#violations"' not in text
    assert "Not checked: no repolens.yml" in text
    assert '<td class="status-new">' not in text and "breaks a rule" not in text  # no table, no legend
    data = Page(text).data()
    assert data["scan"]["violations"] is None and data["violation_status"] is None
    assert 'class="edge violation"' not in text and "stroke-dasharray" not in text


def test_new_and_known_violations_are_labelled(tmp_path: Path) -> None:
    baseline = tmp_path / "accepted.json"
    baseline.write_text(
        '{"version": 1, "fingerprints": [{"rule": "layers", "source": "app.controller.web",'
        ' "target": "app.repository.orders", "kind": "import"}]}',
        encoding="utf-8",
    )
    code, text = report(tmp_path, RULES, "--baseline", str(baseline))
    assert code == 0
    section = text.split('<section id="violations"')[1].split("</section>")[0]
    rows = re.findall(r'<tr><td class="status-(new|known)">.*?</td><td>(.*?)</td><td>(.*?)</td>', section)
    found = [
        (status, re.sub(r"<[^>]+>", " ", rule).split()[0], html.unescape(re.sub(r"<[^>]+>", "", dep)))
        for status, rule, dep in rows
    ]
    assert found == [
        ("new", "layers", "app.repository.orders -> app.service.prices"),
        ("new", "no_cycles", "app.repository.orders -> app.service.prices"),
        ("new", "no_cycles", "app.service.checkout -> app.repository.orders"),
        ("known", "layers", "app.controller.web -> app.repository.orders"),
    ]
    assert section.count(">in baseline<") == 1 and section.count(">new<") == 3
    assert "2 new violations in repolens.yml, 1 known from the baseline (accepted.json)." in text
    assert Page(text).data()["violation_status"] == ["known", "new", "new"]


def plain(part: str) -> str:
    """The text a reader sees, without tags."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", part)).split())


def section_of(text: str, section_id: str) -> str:
    return text.split(f'<section id="{section_id}"')[1].split("</section>")[0]


def test_a_file_that_was_not_read_next_to_no_violations(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = tmp_path / "project"
    write_files(project, {"repolens.yml": "version: 1\nno_cycles: modules\n", "bad.py": "def (:\n"})
    code, text = report(tmp_path, project)
    assert code == 0
    assert Page(text).problems == []
    violations = section_of(text, "violations")
    assert "No violations." not in text
    assert plain(violations).endswith(
        "No new violations in the files that could be read. "
        "1 file could not be read and was not checked. See Problems ."
    )
    assert '<a href="#problems">Problems</a>' in violations
    summary = section_of(text, "summary")
    assert "0 new violations in the files that could be read (rules: repolens.yml)." in plain(summary)
    assert "Files with errors 1 (could not be read, see Problems )" in plain(summary)
    assert '<a href="#problems">Problems</a>' in summary
    # The same sentence as the command line.
    capsys.readouterr()
    assert cli.main(["check", str(project)]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() in plain(violations)
    assert "1 file could not be read and was not checked." in captured.err


def test_a_file_that_was_not_read_next_to_a_violation(tmp_path: Path) -> None:
    project = tmp_path / "project"
    shutil.copytree(RULES, project)
    write_files(project, {"bad.py": "def (:\n", "worse.py": "def (:\n"})
    code, text = report(tmp_path, project)
    assert code == 0
    violations = section_of(text, "violations")
    note = (
        "This list may be incomplete: 2 files could not be read and were not checked. See Problems ."
    )
    assert note in plain(violations.split("<table")[0])  # before the table, not after it
    assert '<a href="#problems">Problems</a>' in violations
    assert violations.count('class="status-new"') == 4  # the violations are still there
    assert "3 new violations in the files that could be read (rules: repolens.yml)." in plain(
        section_of(text, "summary")
    )


def test_a_file_that_was_not_read_does_not_look_like_a_fixed_violation(tmp_path: Path) -> None:
    project = tmp_path / "project"
    shutil.copytree(RULES, project)
    assert cli.main(["baseline", "update", str(project)]) == 0
    with (project / "app" / "controller" / "web.py").open("a") as handle:
        handle.write("def (:\n")
    code, text = report(tmp_path, project)
    assert code == 0
    violations = plain(section_of(text, "violations"))
    assert "Note: 1 baseline entry is no longer found. It may belong to a file that could not be read" in violations
    assert "to remove it" not in violations


def test_unread_files_are_shown_without_a_config(tmp_path: Path) -> None:
    project = tmp_path / "project"
    write_files(project, {"bad.py": "def (:\n"})
    code, text = report(tmp_path, project)
    assert "Files with errors 1 (could not be read, see Problems )" in plain(section_of(text, "summary"))
    assert "in the files that could be read" not in text  # no rules were checked


def test_no_word_about_unread_files_when_every_file_was_read(tmp_path: Path) -> None:
    project = tmp_path / "project"
    write_files(project, {"repolens.yml": "version: 1\nno_cycles: modules\n", "good.py": ""})
    code, text = report(tmp_path, project)
    assert code == 0
    assert "<p>No violations.</p>" in text
    assert "<dt>Files with errors</dt><dd>0</dd>" in text
    assert "0 new violations in repolens.yml. No baseline was used." in text
    assert "could not be read" not in text and "may be incomplete" not in text


def test_the_panel_data_lists_each_package_and_its_dependencies(tmp_path: Path) -> None:
    code, text = report(tmp_path, RULES)
    data = Page(text).data()
    edges = data["scan"]["edges"]
    nodes = {node["label"]: node for node in data["map"]["nodes"]}
    service = nodes["app.service"]
    assert service["layer"] == "service"
    assert service["members"] == ["app.service", "app.service.checkout", "app.service.prices"]

    def pairs(indices: list[int]) -> list[str]:
        return [f"{edges[i]['source']} -> {edges[i]['target']}" for i in indices]

    assert pairs(service["in"]) == [
        "app.controller.web -> app.service.checkout",
        "app.repository.orders -> app.service.prices",
    ]
    assert pairs(service["out"]) == ["app.service.checkout -> app.repository.orders"]
    assert service["inside"] == []
    assert nodes["app"]["layer"] == "not in a layer"


def test_config_rows_are_the_layers_in_file_order(tmp_path: Path) -> None:
    code, text = report(tmp_path, RULES)
    names = re.findall(r'<text class="band-name"[^>]*>(.*?)</text>', text)
    assert names == ["controller", "service", "repository", "not in a layer"]


def test_cycle_and_violation_edges_are_marked(tmp_path: Path) -> None:
    code, text = report(tmp_path, RULES)
    page = Page(text)
    label = {node["id"]: node["label"] for node in page.data()["map"]["nodes"]}
    arrows = {}
    for match in re.finditer(
        r'<g class="(edge[^"]*)" data-source="(\w+)" data-target="(\w+)">.*?<path d="[^"]*"([^>]*)/>', text
    ):
        css, source, target, rest = match.groups()
        arrows[(label[source], label[target])] = (set(css.split()), "stroke-dasharray" in rest)
    labels = {
        (label[s], label[t]): value
        for s, t, value in re.findall(
            r'<g class="edge-label[^"]*" data-source="(\w+)" data-target="(\w+)">.*?<text[^>]*>([^<]*)</text>', text
        )
    }
    # Allowed: plain line, no label word.
    assert arrows[("app.controller", "app.service")] == ({"edge"}, False)
    assert labels[("app.controller", "app.service")] == "1"
    # Breaks a layer rule, no loop: warning colour class and dashed.
    assert arrows[("app.controller", "app.repository")] == ({"edge", "violation"}, True)
    assert labels[("app.controller", "app.repository")] == "1"
    # The loop between service and repository: cycle class and the label word,
    # and dashed too, because no_cycles: packages forbids it.
    for pair in [("app.service", "app.repository"), ("app.repository", "app.service")]:
        assert arrows[pair] == ({"edge", "cycle", "violation"}, True)
        assert labels[pair] == "1 (cycle)"
    # The legend explains all three.
    assert "labelled (cycle)" in text and "orange, dashed" in text


def test_a_loop_is_marked_without_a_config(tmp_path: Path) -> None:
    code, text = report(tmp_path, rules_without_config(tmp_path))
    assert text.count('<g class="edge cycle" data-source') == 2  # not counting the legend
    assert "Loop 1: app.repository, app.service" in text


def test_box_labels_get_text_length_only_when_too_wide() -> None:
    wide = "\u6570\u636e" * 10  # 20 wide characters: about 300px, more than a box holds
    narrow = "a" * 40  # the longest label a box takes, cut to fit
    modules = [Module(f"{name}.m", "python", f"{name}/m.py") for name in (narrow, wide)]
    scan = ScanResult(language_roots={"python": ["."]}, modules=modules, edges=[], cycles=[])
    text = render_report(scan, folder="wide")
    node = r'<g class="node".*?<rect class="box"[^>]*width="(\d+)".*?<text ([^>]*)>(.*?)</text>'
    labels = re.findall(node, text)
    assert len(labels) == 2
    fitted = {html.unescape(label): (int(width), attrs) for width, attrs, label in labels}
    width, attrs = fitted[wide]
    assert f'textLength="{width - 24}" lengthAdjust="spacingAndGlyphs"' in attrs
    width, attrs = fitted["..." + narrow[-25:]]
    assert width <= 240 and "textLength" not in attrs
    assert render_report(scan, folder="wide") == text


# --- size limits -----------------------------------------------------------


def test_above_300_packages_the_map_is_not_drawn() -> None:
    text = render_report(synthetic(MAX_PACKAGES + 1, 1), folder="big")
    assert "<svg" not in text
    assert f"this project has {MAX_PACKAGES + 1} packages, and the limit is {MAX_PACKAGES}" in text
    assert len(table_rows(text, "modules-table")) == MAX_PACKAGES + 1
    assert Page(text).problems == []
    assert Page(text).data()["map"] == {"drawn": False, "edges": [], "nodes": []}
    # Exactly at the limit, the map is drawn.
    assert '<svg id="map-svg"' in render_report(synthetic(MAX_PACKAGES, 1), folder="big")


def test_5000_modules_in_under_10_seconds() -> None:
    # The scan itself is not timed: it is the same as for `repolens scan`.
    # Writing 5000 files and reading them cold depends mostly on the disk.
    result = synthetic(250, 20)
    assert len(result.modules) == 5000
    start = time.perf_counter()
    text = render_report(result, folder="big")
    seconds = time.perf_counter() - start
    assert seconds < 10, seconds
    assert '<svg id="map-svg"' in text  # 250 packages: the map was laid out and drawn
    assert len(table_rows(text, "modules-table")) == 5000


# --- command line ----------------------------------------------------------


def test_bad_input_exits_2_before_the_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_scan(*args: object, **kwargs: object) -> None:
        raise AssertionError("the scan must not start")

    monkeypatch.setattr(cli, "scan_project", no_scan)
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    cases = [
        ["report", str(RULES), "-o", str(tmp_path / "missing" / "r.html")],
        ["report", str(RULES), "-o", str(tmp_path)],
        ["report", str(tmp_path / "nope"), "-o", str(tmp_path / "r.html")],
        ["report", str(RULES), "-o", str(tmp_path / "r.html"), "--baseline", str(broken)],
        ["report", str(rules_without_config(tmp_path)), "-o", str(tmp_path / "r.html"), "--baseline", str(broken)],
    ]
    for argv in cases:
        assert cli.main(argv) == 2, argv
        assert "repolens: error:" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["report", str(RULES)])  # -o is required
    assert exit_info.value.code == 2
