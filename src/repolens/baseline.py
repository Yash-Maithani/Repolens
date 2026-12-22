"""The baseline: violations that are known and accepted for now (SPEC.md section 7d).

A violation is stored as fingerprints: rule, source, target and edge kind.
Never a line number, so editing a file does not make an old violation look
new. A layer violation has one fingerprint. A cycle has one per edge, and it
is known only if all of them are in the baseline, so a new edge that makes
an accepted loop bigger is still reported.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from repolens.model import CycleViolation, LayerViolation

DEFAULT_NAME = "repolens-baseline.json"
VERSION = 1
RULES = ("layers", "no_cycles")
KINDS = ("import", "same_package", "qualified")  # only resolved edges can break a rule

Violation = LayerViolation | CycleViolation


class BaselineError(Exception):
    """The baseline file is wrong. The message is shown, and the CLI exits with 2."""


@dataclass(frozen=True, order=True)
class Fingerprint:
    rule: str
    source: str
    target: str
    kind: str


@dataclass(frozen=True)
class Comparison:
    new: list[Violation]  # not (fully) in the baseline: these fail the check
    known: list[Violation]  # all fingerprints are in the baseline
    stale: list[Fingerprint]  # in the baseline, but no current violation has it


def fingerprints(violation: Violation) -> list[Fingerprint]:
    if isinstance(violation, LayerViolation):
        edges = [violation.edge]
        rule = "layers"
    else:
        edges = list(violation.edges)
        rule = "no_cycles"
    return sorted({Fingerprint(rule, e.source, e.target, e.kind.value) for e in edges})


def compare(violations: Iterable[Violation], baseline: frozenset[Fingerprint]) -> Comparison:
    new: list[Violation] = []
    known: list[Violation] = []
    seen: set[Fingerprint] = set()
    for violation in violations:
        prints = fingerprints(violation)
        seen.update(prints)
        (known if all(p in baseline for p in prints) else new).append(violation)
    return Comparison(new, known, sorted(baseline - seen))


def to_json(prints: Iterable[Fingerprint]) -> str:
    """The baseline file: sorted and without duplicates, so the same violations give the same bytes."""
    data = {
        "version": VERSION,
        "fingerprints": [
            {"rule": p.rule, "source": p.source, "target": p.target, "kind": p.kind}
            for p in sorted(set(prints))
        ],
    }
    return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def load_baseline(path: Path) -> frozenset[Fingerprint]:
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except OSError as exc:
        raise BaselineError(f"cannot read it: {exc.strerror or type(exc).__name__}") from None
    except UnicodeDecodeError:
        raise BaselineError("it is not valid UTF-8") from None
    return parse_baseline(text)


def parse_baseline(text: str) -> frozenset[Fingerprint]:
    try:
        data = json.loads(text, object_pairs_hook=_no_repeated_keys)
    except json.JSONDecodeError as exc:
        raise BaselineError(f"line {exc.lineno}: not valid JSON: {exc.msg}") from None
    except RecursionError:
        raise BaselineError("not valid JSON") from None

    _keys(data, "the file", ("fingerprints", "version"))
    if type(data["version"]) is not int or data["version"] != VERSION:
        raise BaselineError(f"version must be {VERSION}")
    entries = data["fingerprints"]
    if not isinstance(entries, list):
        raise BaselineError("fingerprints must be a list")
    prints: set[Fingerprint] = set()
    for number, entry in enumerate(entries, start=1):
        where = f"fingerprint {number}"
        _keys(entry, where, ("kind", "rule", "source", "target"))
        if not all(isinstance(v, str) and v for v in entry.values()):
            raise BaselineError(f"{where}: every value must be a non-empty text")
        if entry["rule"] not in RULES:
            raise BaselineError(f"{where}: rule must be one of: {', '.join(RULES)}")
        if entry["kind"] not in KINDS:
            raise BaselineError(f"{where}: kind must be one of: {', '.join(KINDS)}")
        fingerprint = Fingerprint(**entry)
        if fingerprint in prints:
            raise BaselineError(f"{where} appears twice; run `repolens baseline update`")
        prints.add(fingerprint)
    return frozenset(prints)


def _no_repeated_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    for key in keys:
        if keys.count(key) > 1:
            raise BaselineError(f"'{key}' appears twice")
    return dict(pairs)


def _keys(value: Any, where: str, expected: tuple[str, ...]) -> None:
    if not isinstance(value, dict) or sorted(value) != sorted(expected):
        raise BaselineError(f"{where} must be an object with exactly the keys: {', '.join(expected)}")
