"""Command-line interface (SPEC.md section 4).

    repolens init <path> [--exclude PATTERN]...
    repolens scan <path> [-o FILE] [--exclude PATTERN]... [--config FILE]
    repolens check <path> [--config FILE] [--baseline FILE] [--exclude PATTERN]... [--format text|github]
    repolens baseline update <path> [--config FILE] [--baseline FILE] [--exclude PATTERN]...
    repolens report <path> -o FILE [--config FILE] [--baseline FILE] [--exclude PATTERN]...

Exit codes: 0 success, 1 `check` found new violations, 2 a usage problem (bad
path or arguments, a missing or wrong config or baseline, or a file that
cannot be written). Files that cannot be read never change the exit code, but
`check` and `baseline update` warn about each of them.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from repolens import __version__
from repolens import baseline as baseline_file
from repolens.baseline import BaselineError, Fingerprint, compare, fingerprints
from repolens.config import DEFAULT_NAME, Config, ConfigError, load_config
from repolens.html_report import render_report
from repolens.model import ScanResult
from repolens.output import to_json
from repolens.report import format_github, format_text, github_prefix, unread_warnings
from repolens.rules import unmatched_patterns
from repolens.scan import scan as scan_project
from repolens.starter import starter_config

EXIT_OK = 0
EXIT_VIOLATIONS = 1
EXIT_USAGE = 2


class UsageError(Exception):
    """Stops the command with exit code 2. The message goes to stderr."""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repolens",
        description="Local-first static architecture analysis for Python and Java projects.",
    )
    parser.add_argument("--version", action="version", version=f"repolens {__version__}")
    commands = parser.add_subparsers(dest="command")

    init = commands.add_parser(
        "init", help=f"write a starter {DEFAULT_NAME} that lists the packages of the project"
    )
    _add_project(init)

    scan = commands.add_parser("scan", help="scan a project and write its import graph as JSON")
    _add_common(scan)
    scan.add_argument("-o", "--output", metavar="FILE", help="write JSON to FILE instead of stdout")

    check = commands.add_parser(
        "check", help="exit with 1 if the project breaks its rules (violations in the baseline are allowed)"
    )
    _add_common(check)
    _add_baseline_option(check)
    check.add_argument(
        "--format",
        choices=["text", "github"],
        default="text",
        help="github: write new violations as GitHub annotations, shown on their line in a pull request",
    )

    baseline = commands.add_parser("baseline", help="manage the baseline of accepted violations")
    baseline_commands = baseline.add_subparsers(dest="baseline_command")
    update = baseline_commands.add_parser(
        "update", help="write all current violations to the baseline, replacing it"
    )
    _add_common(update)
    _add_baseline_option(update)

    report = commands.add_parser(
        "report", help="write a self-contained HTML report: map, cycles, violations and modules"
    )
    _add_common(report)
    _add_baseline_option(report)
    report.add_argument(
        "-o", "--output", metavar="FILE", required=True, help="write the HTML report to FILE"
    )
    return parser


def _add_project(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("path", help="folder of the project to scan")
    parser.add_argument(
        "--exclude",
        metavar="PATTERN",
        action="append",  # repeatable: each --exclude adds one pattern to a list
        default=[],
        help=(
            "skip .py and .java files whose repo-relative path (with / separators) matches "
            "PATTERN (fnmatch rules; '*' also matches '/'). Repeatable. "
            "Example: --exclude 'tests/fixtures/*'"
        ),
    )


def _add_common(parser: argparse.ArgumentParser) -> None:
    _add_project(parser)
    parser.add_argument(
        "--config",
        metavar="FILE",
        help=f"architecture rules to check (default: {DEFAULT_NAME} in the scanned folder)",
    )


def _add_baseline_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--baseline",
        metavar="FILE",
        help=f"accepted violations (default: {baseline_file.DEFAULT_NAME} in the scanned folder)",
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)  # bad arguments: argparse exits with code 2
    if args.command is None or (args.command == "baseline" and args.baseline_command is None):
        parser.print_usage(sys.stderr)
        return EXIT_USAGE
    try:
        repo_root = Path(args.path)
        if not repo_root.is_dir():
            raise UsageError(f"not a folder: {args.path}")
        if args.command == "init":
            return _init_command(args, repo_root)
        if args.command == "scan":
            return _scan_command(args, repo_root)
        if args.command == "check":
            return _check_command(args, repo_root)
        if args.command == "report":
            return _report_command(args, repo_root)
        return _baseline_update_command(args, repo_root)
    except UsageError as exc:
        print(f"repolens: error: {exc}", file=sys.stderr)
        return EXIT_USAGE


def _init_command(args: argparse.Namespace, repo_root: Path) -> int:
    path = repo_root / DEFAULT_NAME
    if path.exists():  # checked before the scan, to fail fast
        raise UsageError(f"{path} already exists and was not changed")
    modules = scan_project(repo_root, exclude=args.exclude).modules
    if not modules:
        raise UsageError(f"no Python or Java files found in {args.path}")
    try:
        # "x" fails if the file exists, so it can never overwrite one, not
        # even one that appeared during the scan.
        with path.open("xb") as handle:
            handle.write(starter_config(modules).encode("utf-8"))
    except OSError as exc:
        raise UsageError(f"cannot write {path}: {exc.strerror or type(exc).__name__}") from None
    _print(f"Wrote {path}. Edit it, then run: repolens check {args.path}\n")
    return EXIT_OK


def _scan_command(args: argparse.Namespace, repo_root: Path) -> int:
    # Fail fast (D36): check the output location BEFORE the scan, so a typo
    # in -o does not cost a full scan.
    if args.output:
        _check_writable(Path(args.output), args.output)
    result = _scan(args, repo_root, _read_config(args, repo_root, required=False))
    data = to_json(result).encode("utf-8")
    if args.output:
        _write(Path(args.output), args.output, data)
    else:
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()
    return EXIT_OK


def _check_command(args: argparse.Namespace, repo_root: Path) -> int:
    config = _read_config(args, repo_root, required=True)
    # The baseline is also read before the scan, so a broken one fails fast.
    accepted = _read_baseline(args, repo_root)
    result = _scan(args, repo_root, config)
    comparison = compare(result.violations or [], accepted or frozenset())
    used = accepted is not None
    if args.format == "github":
        prefix = github_prefix(repo_root, Path.cwd())
        _print(format_github(comparison, used, prefix, result.errors))
    else:
        _warn_unread(result)
        _print(format_text(comparison, used, result.errors))
    return EXIT_VIOLATIONS if comparison.new else EXIT_OK


def _baseline_update_command(args: argparse.Namespace, repo_root: Path) -> int:
    config = _read_config(args, repo_root, required=True)
    shown = args.baseline or str(repo_root / baseline_file.DEFAULT_NAME)
    path = Path(shown)
    _check_writable(path, shown)
    result = _scan(args, repo_root, config)
    _warn_unread(result)
    prints = {p for v in result.violations or [] for p in fingerprints(v)}
    _write(path, shown, baseline_file.to_json(prints).encode("utf-8"))
    count = "1 fingerprint" if len(prints) == 1 else f"{len(prints)} fingerprints"
    _print(f"Wrote {count} to {shown}.\n")
    return EXIT_OK


def _report_command(args: argparse.Namespace, repo_root: Path) -> int:
    # Everything that can be wrong is checked before the scan, as for scan and check.
    _check_writable(Path(args.output), args.output)
    config = _read_config(args, repo_root, required=False)
    accepted: frozenset[Fingerprint] | None = None
    if config is None:
        if args.baseline:
            raise UsageError(
                f"--baseline needs rules to compare with: create {repo_root / DEFAULT_NAME} "
                "or pass --config FILE"
            )
    else:
        accepted = _read_baseline(args, repo_root)
    result = _scan(args, repo_root, config)
    page = render_report(
        result,
        folder=repo_root.resolve().name or ".",  # a name only, never the absolute path
        config=config,
        config_name=Path(args.config).name if args.config else DEFAULT_NAME,
        baseline=accepted,
        baseline_name=Path(args.baseline).name if args.baseline else baseline_file.DEFAULT_NAME,
    )
    _write(Path(args.output), args.output, page.encode("utf-8"))
    _print(f"Wrote {args.output}.\n")
    return EXIT_OK


def _read_baseline(args: argparse.Namespace, repo_root: Path) -> frozenset[Fingerprint] | None:
    """The accepted fingerprints, or None when no baseline is used."""
    path = Path(args.baseline) if args.baseline else repo_root / baseline_file.DEFAULT_NAME
    if not args.baseline and not path.exists():
        return None
    try:
        return baseline_file.load_baseline(path)
    except BaselineError as exc:
        raise UsageError(f"{path}: {exc}") from None


def _read_config(args: argparse.Namespace, repo_root: Path, required: bool) -> Config | None:
    path = Path(args.config) if args.config else repo_root / DEFAULT_NAME
    if not args.config and not path.exists():
        if required:
            # Checking nothing must never pass.
            raise UsageError(f"no rules to check: create {path} or pass --config FILE")
        return None
    try:
        return load_config(path)
    except ConfigError as exc:
        raise UsageError(f"{path}: {exc}") from None


def _scan(args: argparse.Namespace, repo_root: Path, config: Config | None) -> ScanResult:
    config_path = args.config or str(repo_root / DEFAULT_NAME)
    try:
        result = scan_project(repo_root, exclude=args.exclude, config=config)
    except ConfigError as exc:  # a module in two layers
        raise UsageError(f"{config_path}: {exc}") from None
    if config is not None:
        for layer, pattern in unmatched_patterns(config, result.modules):
            print(
                f"repolens: warning: {config_path}: layer '{layer}': "
                f"the pattern '{pattern}' matches no module",
                file=sys.stderr,
            )
    return result


def _warn_unread(result: ScanResult) -> None:
    for line in unread_warnings(result.errors):
        print(f"repolens: warning: {line}", file=sys.stderr)


def _check_writable(path: Path, shown: str) -> None:
    if not path.parent.is_dir():
        raise UsageError(f"cannot write {shown}: folder does not exist")
    if path.is_dir():
        raise UsageError(f"cannot write {shown}: it is a folder")


def _write(path: Path, shown: str, data: bytes) -> None:
    # Bytes, not text: writing text would let Windows turn "\n" into "\r\n",
    # so the file would differ between machines.
    try:
        path.write_bytes(data)
    except OSError as exc:
        raise UsageError(f"cannot write {shown}: {exc.strerror or type(exc).__name__}") from None


def _print(text: str) -> None:
    # UTF-8 and "\n" on every machine, as for the JSON.
    sys.stdout.buffer.write(text.encode("utf-8"))
    sys.stdout.buffer.flush()


if __name__ == "__main__":
    sys.exit(main())
