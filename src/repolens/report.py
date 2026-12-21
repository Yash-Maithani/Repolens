"""What `repolens check` prints (SPEC.md section 7d)."""

from __future__ import annotations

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

    summary = _count(len(comparison.new), "new violation")
    if baseline_used:
        summary += f", {len(comparison.known)} known from the baseline"
    lines.append(summary[0].upper() + summary[1:] + ".")

    stale = len(comparison.stale)
    if stale:
        entries, them = ("entry is", "it") if stale == 1 else ("entries are", "them")
        lines.append(
            f"Note: {stale} baseline {entries} no longer found. "
            f"Run `repolens baseline update` to remove {them}."
        )
    return "\n".join(lines) + "\n"


def _where(edge: Edge) -> str:
    return f"{edge.evidence.file}:{edge.evidence.line}"


def _kind(edge: Edge) -> str:
    return "" if edge.kind is EdgeKind.IMPORT else f" [{edge.kind.value}]"


def _count(number: int, noun: str) -> str:
    if number == 0:
        return f"no {noun}s"
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"
