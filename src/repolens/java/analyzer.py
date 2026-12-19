"""Run a full Java scan. Like python/analyzer.py, this only connects the steps."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from repolens.java.extractor import JavaFile, extract_file
from repolens.java.modules import LANGUAGE, describe_roots, pick_modules
from repolens.model import FileError, ScanResult
from repolens.scanner import remove_excluded, scan_java_files


def analyze(repo_root: Path, exclude: Iterable[str] = ()) -> ScanResult:
    """Scan the Java project at repo_root.

    exclude holds --exclude patterns (see scanner.remove_excluded).

    Every file is read before anything is resolved: a module id comes from
    the package declaration INSIDE the file, so the list of modules is only
    known after reading all of them.
    """
    errors: list[FileError] = []
    files: list[JavaFile] = []
    for path in remove_excluded(scan_java_files(repo_root), exclude):
        extracted = extract_file(repo_root, path)
        if isinstance(extracted, FileError):
            errors.append(extracted)
        else:
            files.append(extracted)

    chosen, duplicates = pick_modules(files)
    errors.extend(duplicates)
    errors.extend(file.error for _, file in chosen if file.error is not None)
    roots, observations = describe_roots(file for _, file in chosen)

    return ScanResult(
        language_roots={LANGUAGE: roots},
        modules=[module for module, _ in chosen],
        observations=observations,
        errors=errors,
    )
