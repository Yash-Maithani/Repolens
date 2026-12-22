"""What `repolens check` prints (SPEC.md section 7d).

The HTML report uses summary_line, unread_count and stale_note too, so both
say the same about files that could not be read.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path

from repolens.baseline import Comparison
from repolens.model import Edge, EdgeKind, FileError, LayerViolation
from repolens.output import error_sort_key, violation_sort_key


def format_text(
    comparison: Comparison, baseline_used: bool, unread: Sequence[FileError] = ()
) -> str:
    """One line per new layer violation, a block per new loop, then a summary.

    unread only changes the wording of the summary. The files themselves are
    listed by unread_warnings, which goes to stderr.
    """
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

    lines.append(summary_line(comparison, baseline_used, unread))
    if comparison.stale:
        lines.append(f"Note: {stale_note(comparison, unread)}")
    return "\n".join(lines) + "\n"


def unread_warnings(unread: Sequence[FileError]) -> list[str]:
    """One line per file whose dependencies are unknown, then how many there are.

    A broken rule in such a file cannot be found, so the user has to know.
    """
    if not unread:
        return []
    lines = []
    for error in sorted(unread, key=error_sort_key):
        where = error.file if error.line is None else f"{error.file}:{error.line}"
        lines.append(f"{where}: {_unread_message(error)}")
    return [*lines, unread_count(unread)]


def format_github(
    comparison: Comparison,
    baseline_used: bool,
    prefix: str = "",
    unread: Sequence[FileError] = (),
) -> str:
    """GitHub workflow commands: each new violation becomes an error on its line in the diff.

    A file that could not be read becomes a warning.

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
            lines.append(_edge_error("RepoLens: layers", message, e, prefix))
        else:
            members = ", ".join(violation.members)
            for e in violation.edges:
                message = f"part of a loop between {violation.level} {members}: {e.source} -> {e.target}{_kind(e)}"
                lines.append(_edge_error("RepoLens: no_cycles", message, e, prefix))
    for error in sorted(unread, key=error_sort_key):
        title = "RepoLens: not checked"
        lines.append(
            _annotation("warning", title, _unread_message(error), prefix + error.file, error.line)
        )
    if unread:
        lines.append(unread_count(unread))
    lines.append(summary_line(comparison, baseline_used, unread))
    if comparison.stale:
        lines.append(f"::notice title={_property('RepoLens: baseline')}::{_data(stale_note(comparison, unread))}")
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


def _edge_error(title: str, message: str, edge: Edge, prefix: str) -> str:
    return _annotation("error", title, message, prefix + edge.evidence.file, edge.evidence.line)


def _annotation(level: str, title: str, message: str, file: str, line: int | None) -> str:
    at_line = "" if line is None else f",line={line}"
    return f"::{level} file={_property(file)}{at_line},title={_property(title)}::{_data(message)}"


def _unread_message(error: FileError) -> str:
    return f"{error.type}, so its dependencies are unknown"


def unread_count(unread: Sequence[FileError]) -> str:
    files = len({error.file for error in unread})
    if files == 1:
        return "1 file could not be read and was not checked."
    return f"{files} files could not be read and were not checked."


def _data(text: str) -> str:
    # Escaping as in GitHub's own toolkit: these characters would end the command.
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _property(text: str) -> str:
    return _data(text).replace(":", "%3A").replace(",", "%2C")


def summary_line(comparison: Comparison, baseline_used: bool, unread: Sequence[FileError]) -> str:
    summary = _count(len(comparison.new), "new violation")
    if unread:
        # Never suggest that everything was checked, also not to somebody who
        # reads only this line.
        summary += " in the files that could be read"
    if baseline_used:
        summary += f", {len(comparison.known)} known from the baseline"
    return summary[0].upper() + summary[1:] + "."


def stale_note(comparison: Comparison, unread: Sequence[FileError]) -> str:
    stale = len(comparison.stale)
    entries, them = ("entry is", "it") if stale == 1 else ("entries are", "them")
    if unread:
        # The violation may still be there, in a file that is broken for now.
        return (
            f"{stale} baseline {entries} no longer found. "
            f"{'It' if stale == 1 else 'They'} may belong to a file that could not be read, "
            "so fix those files before you run `repolens baseline update`."
        )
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
