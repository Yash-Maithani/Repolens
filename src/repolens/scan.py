"""Scan a whole repository: every supported language, joined into one result.

Python and Java code cannot import each other, so each language is analysed
on its own and the results are put side by side. Cycles are also found per
language (D62): a Python module and a Java class that happen to have the same
id can then never be mixed up in one graph.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from repolens.config import Config
from repolens.java import analyzer as java_analyzer
from repolens.model import ScanResult
from repolens.python import analyzer as python_analyzer
from repolens.rules import check_cycles, check_layers


def scan(
    repo_root: Path, exclude: Iterable[str] = (), config: Config | None = None
) -> ScanResult:
    """Scan the project at repo_root. exclude holds --exclude patterns.

    With a config, its rules are checked too. Raises ConfigError if a module
    is in two layers.
    """
    patterns = list(exclude)  # used twice, and an iterator can be read only once
    results = [
        python_analyzer.analyze(repo_root, exclude=patterns),
        java_analyzer.analyze(repo_root, exclude=patterns),
    ]
    joined = ScanResult(language_roots={}, violations=None if config is None else [])
    for result in results:
        if result.modules:  # only name a language that the project really has
            joined.language_roots.update(result.language_roots)
        joined.modules.extend(result.modules)
        joined.edges.extend(result.edges)
        joined.observations.extend(result.observations)
        joined.errors.extend(result.errors)
        joined.cycles.extend(result.cycles)
        if config is not None and joined.violations is not None:
            joined.violations.extend(check_layers(config, result.modules, result.edges))
            joined.violations.extend(check_cycles(config, result.modules, result.edges))
    return joined
