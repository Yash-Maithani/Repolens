"""Baseline fingerprints and the baseline file (SPEC.md section 7d)."""

from __future__ import annotations

from pathlib import Path

import pytest

from repolens.baseline import (
    BaselineError,
    Fingerprint,
    compare,
    fingerprints,
    load_baseline,
    parse_baseline,
    to_json,
)
from repolens.model import CycleViolation, Edge, EdgeKind, Evidence, ImportClass, LayerViolation


def edge(source: str, target: str, line: int = 1, kind: EdgeKind = EdgeKind.IMPORT) -> Edge:
    evidence = Evidence(source.replace(".", "/") + ".py", line, "import")
    return Edge(source, target, kind, ImportClass.LOCAL, evidence)


def layer(source: str, target: str, line: int = 1) -> LayerViolation:
    return LayerViolation(edge(source, target, line), "a", "b")


def loop(*edges: Edge) -> CycleViolation:
    members = tuple(sorted({e.source for e in edges}))
    return CycleViolation("modules", members, edges)


def test_layer_fingerprint_has_no_line_number() -> None:
    assert fingerprints(layer("x", "y", line=3)) == [Fingerprint("layers", "x", "y", "import")]
    assert fingerprints(layer("x", "y", line=3)) == fingerprints(layer("x", "y", line=90))


def test_cycle_has_one_fingerprint_per_edge() -> None:
    # Two import lines from x to y are one fingerprint.
    violation = loop(edge("y", "x"), edge("x", "y", 1), edge("x", "y", 2))
    assert fingerprints(violation) == [
        Fingerprint("no_cycles", "x", "y", "import"),
        Fingerprint("no_cycles", "y", "x", "import"),
    ]


def test_same_package_is_part_of_the_fingerprint() -> None:
    violation = LayerViolation(edge("x", "y", kind=EdgeKind.SAME_PACKAGE), "a", "b")
    assert fingerprints(violation)[0].kind == "same_package"


def test_compare() -> None:
    old = layer("x", "y")
    new = layer("x", "z")
    baseline = frozenset(fingerprints(old) + [Fingerprint("layers", "gone", "y", "import")])
    result = compare([old, new], baseline)
    assert result.known == [old]
    assert result.new == [new]
    assert result.stale == [Fingerprint("layers", "gone", "y", "import")]


def test_a_bigger_loop_is_new() -> None:
    accepted = loop(edge("x", "y"), edge("y", "x"))
    bigger = loop(edge("x", "y"), edge("y", "x"), edge("y", "z"), edge("z", "x"))
    baseline = frozenset(fingerprints(accepted))
    assert compare([accepted], baseline).new == []
    assert compare([bigger], baseline).new == [bigger]


def test_file_round_trip_is_sorted_and_stable() -> None:
    prints = [Fingerprint("no_cycles", "b", "a", "import"), Fingerprint("layers", "x", "y", "import")]
    text = to_json(prints + prints)
    assert text == to_json(reversed(prints))
    assert text.endswith("}\n") and "\r" not in text
    assert text.index('"layers"') < text.index('"no_cycles"')
    assert parse_baseline(text) == frozenset(prints)
    assert parse_baseline(to_json([])) == frozenset()


ENTRY = '{"rule": "layers", "source": "x", "target": "y", "kind": "import"}'


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "line 1: not valid JSON"),
        ("[]", "the file must be an object"),
        ('{"version": 1}', "exactly the keys: fingerprints, version"),
        ('{"version": 2, "fingerprints": []}', "version must be 1"),
        ('{"version": true, "fingerprints": []}', "version must be 1"),
        ('{"version": 1, "version": 1, "fingerprints": []}', "'version' appears twice"),
        ('{"version": 1, "fingerprints": {}}', "fingerprints must be a list"),
        ('{"version": 1, "fingerprints": [{"rule": "layers"}]}', "fingerprint 1 must be an object"),
        (f'{{"version": 1, "fingerprints": [{ENTRY.replace(chr(34) + "x", chr(34))}]}}', "non-empty text"),
        (f'{{"version": 1, "fingerprints": [{ENTRY.replace("layers", "layer")}]}}', "rule must be one of"),
        (f'{{"version": 1, "fingerprints": [{ENTRY.replace("import", "dynamic")}]}}', "kind must be one of"),
        (f'{{"version": 1, "fingerprints": [{ENTRY}, {ENTRY}]}}', "fingerprint 2 appears twice"),
        ("[" * 100000, "not valid JSON"),
    ],
)
def test_mistakes_give_a_clear_error(text: str, message: str) -> None:
    with pytest.raises(BaselineError) as excinfo:
        parse_baseline(text)
    assert message in str(excinfo.value)


def test_unreadable_files(tmp_path: Path) -> None:
    with pytest.raises(BaselineError, match="cannot read it"):
        load_baseline(tmp_path / "missing.json")
    bad = tmp_path / "bad.json"
    bad.write_bytes(b'{"version": 1, "fingerprints": ["\xe9"]}')
    with pytest.raises(BaselineError, match="not valid UTF-8"):
        load_baseline(bad)
