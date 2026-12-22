"""Run a full Java scan. Like python/analyzer.py, this only connects the steps."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from repolens.graph import find_cycles
from repolens.java.extractor import JavaFile, extract_file
from repolens.java.modules import LANGUAGE, describe_roots, pick_modules
from repolens.java.resolver import (
    build_index,
    is_local_package_wildcard,
    resolve_full_names,
    resolve_import,
    resolve_uses,
)
from repolens.model import Edge, EdgeKind, FileError, ImportClass, ScanResult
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
    roots, observations = describe_roots(file for _, file in chosen)
    index = build_index(chosen)

    edges: set[Edge] = set()  # a set removes exact duplicates (D13)
    for module, file in chosen:
        if file.error is not None:
            errors.append(file.error)
            continue  # a broken file stays a module but gives no edges (D58)
        found: set[Edge] = set()
        for imp in file.imports:
            if is_local_package_wildcard(imp, index):
                continue  # resolve_uses finds out which classes it is used for
            target, classification = resolve_import(imp, index)
            if classification is ImportClass.LOCAL and target == module.id:
                continue  # a file always sees its own classes (D61)
            found.add(Edge(module.id, target, EdgeKind.IMPORT, classification, imp.evidence))
        found.update(resolve_uses(module, file, index))
        # Last, because a full name only counts if nothing else gave an edge.
        known = {edge.target for edge in found if edge.classification is ImportClass.LOCAL}
        found.update(resolve_full_names(module, file, index, known))
        edges.update(found)

    return ScanResult(
        language_roots={LANGUAGE: roots},
        modules=[module for module, _ in chosen],
        edges=list(edges),
        observations=observations,
        errors=errors,
        cycles=find_cycles(edges),
    )
