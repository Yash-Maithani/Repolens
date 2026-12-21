"""What `repolens check` prints (SPEC.md section 7d)."""

from __future__ import annotations

import os
from pathlib import Path

from repolens.baseline import Comparison
from repolens.model import Edge, EdgeKind, LayerViolation
from repolens.output import violation_sort_key


def format_text(comparison: Comparison, baseline_used: bool) -> str:
    """One line per new layer violation, a block per new loop, then a summary."""
    lines: list[str] = []
    for violation in sorted(comparison.new, key=violation_sort_key):
        if isinstance(violation, LayerViolation):
            e = violation.edge
            lines.append(
                f"{_where(e)}: layers: {e.source} ({violation.source_layer}) -> "
                f"{e.target} ({violation.target_layer}){_kind(e)}"
            )
        else:
            lines.append(f"no_cycles: loop between {violation.level} {', '.join(violation.members)}")
            lines.extend(f"  {_where(e)}: {e.source} -> {e.target}{_kind(e)}" for e in violation.edges)

    lines.append(_summary(comparison, baseline_used))
    if comparison.stale:
        lines.append(f"Note: {_stale_note(comparison)}")
    return "\n".join(lines) + "\n"


def format_github(comparison: Comparison, baseline_used: bool, prefix: str = "") -> str:
    """GitHub workflow commands: each new violation becomes an error on its line in the diff.

    prefix is the scanned folder relative to the repository root ("" or
    "backend/"), because GitHub needs paths from the repository root.
    """
    lines: list[str] = []
    for violation in sorted(comparison.new, key=violation_sort_key):
        if isinstance(violation, LayerViolation):
            e = violation.edge
            message = (
                f"layer '{violation.source_layer}' may not use layer '{violation.target_layer}': "
                f"{e.source} -> {e.target}{_kind(e)}"
            )
            lines.append(_annotation("error", "RepoLens: layers", message, e, prefix))
        else:
            members = ", ".join(violation.members)
            for e in violation.edges:
                message = f"part of a loop between {violation.level} {members}: {e.source} -> {e.target}{_kind(e)}"
                lines.append(_annotation("error", "RepoLens: no_cycles", message, e, prefix))
    lines.append(_summary(comparison, baseline_used))
    if comparison.stale:
        lines.append(f"::notice title={_property('RepoLens: baseline')}::{_data(_stale_note(comparison))}")
    return "\n".join(lines) + "\n"


def github_prefix(repo_root: Path, cwd: Path) -> str:
    """The scanned folder relative to cwd, which is the repository root in a GitHub workflow."""
    try:
        relative = Path(os.path.relpath(repo_root.resolve(), cwd.resolve())).as_posix()
    except ValueError:  # Windows: another drive
        return ""
    if relative == "." or relative.startswith(".."):
        return ""
    return relative + "/"


def _annotation(level: str, title: str, message: str, edge: Edge, prefix: str) -> str:
    file = _property(prefix + edge.evidence.file)
    return f"::{level} file={file},line={edge.evidence.line},title={_property(title)}::{_data(message)}"


def _data(text: str) -> str:
    # Escaping as in GitHub's own toolkit: these characters would end the command.
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _property(text: str) -> str:
    return _data(text).replace(":", "%3A").replace(",", "%2C")


def _summary(comparison: Comparison, baseline_used: bool) -> str:
    summary = _count(len(comparison.new), "new violation")
    if baseline_used:
        summary += f", {len(comparison.known)} known from the baseline"
    return summary[0].upper() + summary[1:] + "."


def _stale_note(comparison: Comparison) -> str:
    stale = len(comparison.stale)
    entries, them = ("entry is", "it") if stale == 1 else ("entries are", "them")
    return (
        f"{stale} baseline {entries} no longer found. "
        f"Run `repolens baseline update` to remove {them}."
    )


def _where(edge: Edge) -> str:
    return f"{edge.evidence.file}:{edge.evidence.line}"


def _kind(edge: Edge) -> str:
    return "" if edge.kind is EdgeKind.IMPORT else f" [{edge.kind.value}]"


def _count(number: int, noun: str) -> str:
    if number == 0:
        return f"no {noun}s"
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
