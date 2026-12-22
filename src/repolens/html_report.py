"""The self-contained HTML report written by `repolens report` (SPEC.md section 7e).

The report is one HTML file that works offline. Its CSS and JavaScript come
from the files in templates/ and are copied into the page. Nothing in it
points to the network, and a Content-Security-Policy tells the browser to
refuse every request anyway.

Text from the scanned code is untrusted. Every piece of text goes through
html.escape before it is put into the page. The data for the script is JSON
in which "<", ">" and "&" are written as \\u003c, \\u003e and \\u0026, so a
line such as </script> in the code can never end the script element.

Nothing here analyses code: the scan, the rules and the baseline come from
the modules that `scan` and `check` use. Everything is sorted and nothing
depends on the time or the machine, so the same input gives the same bytes.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from importlib import resources
from typing import Any

from repolens import __version__
from repolens.baseline import Comparison, Fingerprint, compare
from repolens.config import Config
from repolens.graph import counted_edges
from repolens.layout import (
    LABEL_HEIGHT,
    MARGIN_X,
    NODE_HEIGHT,
    Layout,
    Route,
    compute_layout,
    place_labels,
    route_edges,
)
from repolens.model import (
    CycleViolation,
    Edge,
    EdgeKind,
    ImportClass,
    LayerViolation,
    Module,
    ScanResult,
    edge_sort_key,
)
from repolens.output import to_dict, violation_sort_key
from repolens.report import stale_note, summary_line, unread_count
from repolens.rules import assign_layers, check_cycles, package_of

MAX_PACKAGES = 300  # above this, the map is not drawn: it would be too dense to read
NO_LAYER = "not in a layer"
PROBLEMS_LINK = '<a href="#problems">Problems</a>'
TOP_LEVEL = "(top level)"  # how the package "." is shown: modules that are in no package

# Box widths come from the label length. Labels use a monospace font, where
# a 12px character is at most about 7.5px wide; a wide character (Chinese,
# Japanese, Korean) takes two of those. If a label is still estimated wider
# than its box, its text gets textLength, which makes the browser squeeze it
# to fit whatever font it uses.
BOX_PADDING = 24
MAX_BOX_WIDTH = 240
MAX_LABEL = (MAX_BOX_WIDTH - BOX_PADDING) * 2 // 15

Violation = LayerViolation | CycleViolation
ARROW_HTML = '<span class="to">-&gt;</span>'  # never split between "-" and ">"


@dataclass(frozen=True)
class PackageLoop:
    """Packages that use each other in a loop, and the dependencies between them."""

    language: str
    packages: tuple[str, ...]
    edges: tuple[Edge, ...]


@dataclass(frozen=True)
class MapNode:
    id: str  # "n0", "n1", ... in sorted order of (language, package, layer)
    label: str
    language: str
    package: str
    layer: str | None  # only with a config
    members: tuple[str, ...]  # its module ids, and folders without __init__.py that are imported
    incoming: tuple[int, ...]  # counted dependencies from other boxes (indices into the sorted edges)
    outgoing: tuple[int, ...]  # counted dependencies to other boxes
    inside: tuple[int, ...]  # counted dependencies inside the box


@dataclass(frozen=True)
class MapEdge:
    source: str
    target: str
    edges: tuple[int, ...]  # the module dependencies it stands for
    cycle: bool  # part of a loop between packages
    violation: bool  # at least one of its dependencies breaks a rule


@dataclass(frozen=True)
class PackageMap:
    nodes: tuple[MapNode, ...]
    edges: tuple[MapEdge, ...]
    packages: int  # distinct (language, package) pairs
    rows: tuple[tuple[str, tuple[str, ...]], ...] | None  # (layer name, node ids), with a config


def render_report(
    result: ScanResult,
    folder: str,
    config: Config | None = None,
    config_name: str = "",
    baseline: frozenset[Fingerprint] | None = None,
    baseline_name: str = "",
) -> str:
    """Return the whole report as one HTML document.

    folder: the name of the scanned folder, shown in the title.
    config: the rules that were checked (result.violations is then a list).
    baseline: the accepted fingerprints, or None if no baseline was used.
    """
    edges = sorted(result.edges, key=edge_sort_key)  # the order of the JSON output
    modules = sorted(result.modules, key=lambda m: (m.id, m.path))
    loops = package_loops(modules, edges)

    comparison: Comparison | None = None
    flagged: set[Edge] = set()
    if config is not None and result.violations is not None:
        comparison = compare(result.violations, baseline or frozenset())
        for violation in result.violations:
            flagged.update([violation.edge] if isinstance(violation, LayerViolation) else violation.edges)

    package_map = build_map(modules, edges, config, flagged, loops)
    drawn = package_map.packages <= MAX_PACKAGES
    layout: Layout | None = None
    routes: list[Route] = []
    if drawn:
        widths = {node.id: _box_width(node.label) for node in package_map.nodes}
        pairs = [(edge.source, edge.target) for edge in package_map.edges]
        groups = None if package_map.rows is None else [ids for _, ids in package_map.rows]
        layout = compute_layout(widths, pairs, widths, groups)
        routes = route_edges(layout, pairs)

    context = _Context(
        folder=folder,
        modules=modules,
        edges=edges,
        result=result,
        config=config,
        config_name=config_name,
        baseline_used=baseline is not None,
        baseline_name=baseline_name,
        comparison=comparison,
        loops=loops,
        package_map=package_map,
        layout=layout,
        routes=routes,
    )
    sections = [_summary(context)]
    if comparison is not None:
        sections.append(_violations(context))
    sections += [_cycles(context), _map(context), _modules(context), _problems(context)]

    body = _header(context) + '<main class="page">\n' + "".join(sections) + "</main>\n"
    return _page(folder, body, _data(context))


def package_loops(modules: Sequence[Module], edges: Sequence[Edge]) -> list[PackageLoop]:
    """Every loop between packages, per language, found by the no_cycles rule itself."""
    by_path = {module.path: module for module in modules}
    loops: list[PackageLoop] = []
    for language in sorted({module.language for module in modules}):
        own = [module for module in modules if module.language == language]
        own_edges = [edge for edge in edges if _language(edge, by_path) == language]
        for found in check_cycles(Config(no_cycles="packages"), own, own_edges):
            loops.append(PackageLoop(language, found.members, found.edges))
    return sorted(loops, key=lambda loop: (loop.packages, loop.language))


def build_map(
    modules: Sequence[Module],
    edges: Sequence[Edge],
    config: Config | None,
    flagged: Iterable[Edge],
    loops: Sequence[PackageLoop],
) -> PackageMap:
    """One box per package, or per package and layer with a config; arrows between boxes.

    edges must be sorted with edge_sort_key: arrows refer to them by index.
    """
    by_path = {module.path: module for module in modules}
    index = {edge: number for number, edge in enumerate(edges)}
    counted = [(index[edge], edge, _language(edge, by_path)) for edge in counted_edges(edges)]

    # The package of everything that can be in a box. A target that is not a
    # module is a Python folder without __init__.py: it is a package itself,
    # as in the no_cycles rule. Real modules then replace these entries.
    package: dict[tuple[str, str], str] = {}
    for _, edge, language in counted:
        package[(language, edge.target)] = edge.target
    for module in modules:
        package[(module.language, module.id)] = package_of(module)

    layer_names = [layer.name for layer in config.layers] if config is not None else []
    layer_number: dict[tuple[str, str], int] = {}
    if config is not None:
        position = {name: number for number, name in enumerate(layer_names)}
        for language in sorted({language for language, _ in package}):
            ids = sorted(name for lang, name in package if lang == language)
            layer_of = assign_layers(ids, config.layers)
            for name in ids:
                layer = layer_of.get(name)
                layer_number[(language, name)] = position[layer.name] if layer else len(layer_names)

    def key_of(item: tuple[str, str]) -> tuple[str, str, int]:
        return (item[0], package[item], layer_number.get(item, 0))

    members: dict[tuple[str, str, int], list[str]] = {}
    for item in sorted(package):
        members.setdefault(key_of(item), []).append(item[1])
    keys = sorted(members)
    node_id = {key: f"n{number}" for number, key in enumerate(keys)}
    node_of = {item: node_id[key_of(item)] for item in package}

    incoming: dict[str, list[int]] = {}
    outgoing: dict[str, list[int]] = {}
    inside: dict[str, list[int]] = {}
    grouped: dict[tuple[str, str], list[int]] = {}
    for number, edge, language in counted:
        source = node_of[(language, edge.source)]
        target = node_of[(language, edge.target)]
        if source == target:
            inside.setdefault(source, []).append(number)
        else:
            outgoing.setdefault(source, []).append(number)
            incoming.setdefault(target, []).append(number)
            grouped.setdefault((source, target), []).append(number)

    # Labels: the package name, plus the language or the layer if the same
    # package name would otherwise appear on two boxes.
    languages = Counter(package_name for _, package_name in {(k[0], k[1]) for k in keys})
    boxes_per_package = Counter((k[0], k[1]) for k in keys)
    nodes: list[MapNode] = []
    for key in keys:
        language, package_name, layer = key
        layer_name = None
        if config is not None:
            layer_name = layer_names[layer] if layer < len(layer_names) else NO_LAYER
        label = TOP_LEVEL if package_name == "." else package_name
        if languages[package_name] > 1:
            label += f" ({language})"
        if boxes_per_package[(language, package_name)] > 1:
            label += f" [{layer_name}]"
        identifier = node_id[key]
        nodes.append(
            MapNode(
                id=identifier,
                label=label,
                language=language,
                package=package_name,
                layer=layer_name,
                members=tuple(members[key]),
                incoming=tuple(incoming.get(identifier, [])),
                outgoing=tuple(outgoing.get(identifier, [])),
                inside=tuple(inside.get(identifier, [])),
            )
        )

    # An arrow is part of a loop if both ends are different packages of the
    # same loop between packages.
    loop_of = {(loop.language, name): n for n, loop in enumerate(loops) for name in loop.packages}
    key_by_id = {node_id[key]: key for key in keys}
    flagged_set = set(flagged)
    arrows: list[MapEdge] = []
    for (source, target), numbers in sorted(grouped.items()):
        a, b = key_by_id[source], key_by_id[target]
        loop = loop_of.get((a[0], a[1]))
        cycle = a[1] != b[1] and loop is not None and loop == loop_of.get((b[0], b[1]))
        violation = any(edges[number] in flagged_set for number in numbers)
        arrows.append(MapEdge(source, target, tuple(numbers), cycle, violation))

    rows = None
    if config is not None:
        rows = tuple(
            (name, ids)
            for number, name in enumerate(layer_names + [NO_LAYER])
            if (ids := tuple(node_id[key] for key in keys if key[2] == number))
        )
    return PackageMap(
        nodes=tuple(nodes),
        edges=tuple(arrows),
        packages=len({(key[0], key[1]) for key in keys}),
        rows=rows,
    )


# --- page parts ------------------------------------------------------------


@dataclass(frozen=True)
class _Context:
    folder: str
    modules: list[Module]
    edges: list[Edge]
    result: ScanResult
    config: Config | None
    config_name: str
    baseline_used: bool
    baseline_name: str
    comparison: Comparison | None
    loops: list[PackageLoop]
    package_map: PackageMap
    layout: Layout | None
    routes: list[Route]


def _header(c: _Context) -> str:
    links = [("summary", "Summary")]
    if c.comparison is not None:
        links.append(("violations", "Violations"))
    links += [("cycles", "Cycles"), ("map", "Dependency map"), ("modules", "Modules"), ("problems", "Problems")]
    items = "".join(f'<li><a href="#{anchor}">{text}</a></li>' for anchor, text in links)
    return (
        '<header class="page page-header">\n'
        f"<h1>RepoLens report: <code>{_e(c.folder)}</code></h1>\n"
        f'<p class="muted">Static scan by RepoLens {_e(__version__)}. No code was run.</p>\n'
        f'<nav aria-label="Sections"><ul>{items}</ul></nav>\n'
        "</header>\n"
    )


def _summary(c: _Context) -> str:
    languages = Counter(module.language for module in c.modules)
    per_language = ", ".join(
        f"{_title(language)} {languages[language]}" for language in sorted(languages)
    )
    module_text = _count(len(c.modules), "module") + (f" ({per_language})" if per_language else "")
    counted = len(counted_edges(c.edges))
    unresolved = sum(1 for e in c.edges if e.classification is ImportClass.UNRESOLVED)

    if c.comparison is None:
        rules = "Not checked: no repolens.yml in the scanned folder and no --config."
    else:
        rules = _count(len(c.comparison.new), "new violation")
        if c.result.errors:
            rules += f" in the files that could be read (rules: {_e(c.config_name)})"
        else:
            rules += f" in {_e(c.config_name)}"
        if c.baseline_used:
            rules += f", {len(c.comparison.known)} known from the baseline ({_e(c.baseline_name)})."
        else:
            rules += ". No baseline was used."

    errors = str(len(c.result.errors))
    if c.result.errors:
        errors += f" (could not be read, see {PROBLEMS_LINK})"

    rows = [
        ("Folder", f"<code>{_e(c.folder)}</code>"),
        ("Modules", module_text),
        ("Packages", str(c.package_map.packages)),
        ("Counted dependencies", f"{counted} (local imports and same-package uses)"),
        ("Cycles between modules", str(len(c.result.cycles))),
        ("Loops between packages", str(len(c.loops))),
        ("Rules", rules),
        ("Unresolved imports", str(unresolved)),
        ("Files with errors", errors),
        ("Observations", str(len(c.result.observations))),
    ]
    items = "".join(f"<dt>{name}</dt><dd>{value}</dd>\n" for name, value in rows)
    return _section("summary", "Summary", f'<dl class="summary">\n{items}</dl>\n')


def _violations(c: _Context) -> str:
    comparison = c.comparison
    assert comparison is not None and c.config is not None
    layers = ", ".join(layer.name for layer in c.config.layers) or "none"
    parts = [
        f"<p>Checked with <code>{_e(c.config_name)}</code>. Layers: {_e(layers)}. "
        f"no_cycles: <code>{_e(c.config.no_cycles)}</code>. "
        "New violations come first; they fail <code>repolens check</code>.</p>\n"
    ]
    unread = c.result.errors
    if comparison.stale:
        # The note marks the command with backticks, as text on a terminal does.
        note = re.sub(r"`([^`]+)`", r"<code>\1</code>", _e(stale_note(comparison, unread)))
        parts.append(f"<p>Note: {note}</p>\n")
    new = set(comparison.new)
    ordered = sorted(
        comparison.new + comparison.known, key=lambda v: (v not in new, violation_sort_key(v))
    )
    # A broken rule in a file that could not be read is not found, so neither
    # an empty list nor a list with violations may look complete (D114).
    not_read = f"{unread_count(unread)} See {PROBLEMS_LINK}." if unread else ""
    if not ordered:
        if unread:
            summary = _e(summary_line(comparison, c.baseline_used, unread))
            parts.append(f"<p>{summary} {not_read}</p>\n")
        else:
            parts.append("<p>No violations.</p>\n")
        return _section("violations", "Violations", "".join(parts))

    if unread:
        parts.append(f"<p>This list may be incomplete: {not_read}</p>\n")

    head = _head(["Status", "Rule", "Dependency", "Location", "Evidence"])
    groups: list[str] = []
    for violation in ordered:
        status = (
            '<td class="status-new">new</td>' if violation in new else '<td class="status-known">in baseline</td>'
        )
        if isinstance(violation, LayerViolation):
            e = violation.edge
            rule = (
                f'<td>layers<br><span class="muted">{_e(violation.source_layer)} may not use '
                f"{_e(violation.target_layer)}</span></td>"
            )
            groups.append(f"<tbody><tr>{status}{rule}{_edge_cells(e)}</tr></tbody>\n")
        else:
            members = ", ".join(violation.members)
            title = (
                f"Loop between {_e(violation.level)} {_e(members)}: "
                f"{_count(len(violation.edges), 'dependency', 'dependencies')}"
            )
            rows = "".join(
                f"<tr>{status}<td>no_cycles</td>{_edge_cells(e)}</tr>" for e in violation.edges
            )
            groups.append(
                f'<tbody><tr><th scope="rowgroup" colspan="5">{title}</th></tr>{rows}</tbody>\n'
            )
    parts.append(_table("violations-h", head, "".join(groups), grouped=True))
    return _section("violations", "Violations", "".join(parts))


def _cycles(c: _Context) -> str:
    parts = ['<h3 id="module-cycles-h">Cycles between modules</h3>\n']
    if not c.result.cycles:
        parts.append("<p>No cycles between modules.</p>\n")
    else:
        groups = []
        for number, cycle in enumerate(c.result.cycles, start=1):
            title = f"Cycle {number}: {_e(', '.join(cycle.modules))}"
            rows = "".join(f"<tr>{_edge_cells(e)}</tr>" for e in cycle.edges)
            groups.append(f'<tbody><tr><th scope="rowgroup" colspan="3">{title}</th></tr>{rows}</tbody>\n')
        parts.append(
            _table("module-cycles-h", _head(["Dependency", "Location", "Evidence"]), "".join(groups), True)
        )

    parts.append('<h3 id="package-loops-h">Loops between packages</h3>\n')
    parts.append(
        "<p>Packages that use each other, even when no single module comes back to itself. "
        "These are the arrows labelled (cycle) in the dependency map.</p>\n"
    )
    if not c.loops:
        parts.append("<p>No loops between packages.</p>\n")
    else:
        groups = []
        for number, loop in enumerate(c.loops, start=1):
            names = ", ".join(TOP_LEVEL if p == "." else p for p in loop.packages)
            title = f"Loop {number}: {_e(names)}"
            rows = "".join(f"<tr>{_edge_cells(e)}</tr>" for e in loop.edges)
            groups.append(f'<tbody><tr><th scope="rowgroup" colspan="3">{title}</th></tr>{rows}</tbody>\n')
        parts.append(
            _table("package-loops-h", _head(["Dependency", "Location", "Evidence"]), "".join(groups), True)
        )
    return _section("cycles", "Cycles", "".join(parts))


def _map(c: _Context) -> str:
    pm = c.package_map
    if pm.rows is None:
        how = (
            "A package is drawn above the packages it uses. Packages in a loop share a row, "
            "and arrows between them are drawn as arcs."
        )
    else:
        how = (
            f"Rows are the layers of <code>{_e(c.config_name)}</code>, in the order of the file. "
            "A package with modules in more than one layer has a box in each, "
            "named <code>package [layer]</code>."
        )
    parts = [
        "<p>One box per package. An arrow from A to B means that modules in A use modules in B; "
        f"the number counts those dependencies. {how}</p>\n",
        '<form id="search" class="search" role="search" hidden>'
        '<label for="search-input">Find a package or module</label>'
        '<input id="search-input" type="search" autocomplete="off" spellcheck="false">'
        '<p id="search-status" class="muted" aria-live="polite"></p>'
        "</form>\n",
    ]
    if c.layout is None:
        parts.append(
            f"<p>The map is not drawn: this project has {pm.packages} packages, and the limit is "
            f"{MAX_PACKAGES}, because a larger drawing is too dense to read. Every module and "
            "dependency is still listed in the tables of this report.</p>\n"
        )
        return _section("map", "Dependency map", "".join(parts))

    parts.append(_legend(c.comparison is not None))
    parts.append(
        "<noscript><p>Turn on JavaScript to select a package and to search. "
        "The tables below hold the same information.</p></noscript>\n"
    )
    parts.append(
        '<div class="map-layout">\n'
        '<div class="map-scroll" role="region" aria-label="Dependency map, scrollable" tabindex="0">\n'
        f"{_svg(c)}"
        "</div>\n"
        '<aside id="panel" class="panel" aria-label="Package details" tabindex="0" hidden>\n'
        '<p id="panel-status" class="visually-hidden" aria-live="polite"></p>\n'
        '<div id="panel-body"><p class="muted">Select a package in the map to see its modules '
        "and their dependencies.</p></div>\n"
        "</aside>\n"
        "</div>\n"
    )
    return _section("map", "Dependency map", "".join(parts))


def _legend(with_rules: bool) -> str:
    def sample(css: str, dashed: bool, label: str) -> str:
        dash = ' stroke-dasharray="6 4"' if dashed else ""
        width = 48 + _label_width("3 (cycle)")  # the same for every sample, so the texts line up
        return (
            f'<svg class="sample" width="{width}" height="20" viewBox="0 0 {width} 20" aria-hidden="true">'
            f'<g class="edge {css}"><path d="M2 10H40"{dash}/></g>'
            f'<g class="edge-label {css}"><text x="46" y="10" '
            f'dominant-baseline="central">{label}</text></g></svg>'
        )

    items = [
        (sample("", False, "3"), "Dependencies between two packages, with their number"),
        (sample("cycle", False, "3 (cycle)"), "Part of a loop between packages: red, labelled (cycle)"),
    ]
    if with_rules:
        items.append(
            (sample("violation", True, "3"), "Holds a dependency that breaks a rule: orange, dashed")
        )
    rows = "".join(f"<li>{svg}<span>{text}</span></li>" for svg, text in items)
    return f'<ul class="legend" aria-label="Legend">{rows}</ul>\n'


def _svg(c: _Context) -> str:
    layout = c.layout
    assert layout is not None
    pm = c.package_map
    node_by_id = {node.id: node for node in pm.nodes}
    arrows = {(edge.source, edge.target): edge for edge in pm.edges}
    w, h = layout.width, layout.height
    out = [
        f'<svg id="map-svg" class="map" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        'role="group" aria-labelledby="map-title" aria-describedby="map-desc">\n',
        f'<title id="map-title">Dependency map of {_e(c.folder)}</title>\n',
        f'<desc id="map-desc">{_count(len(pm.nodes), "box", "boxes")} and '
        f"{_count(len(pm.edges), 'arrow')}. The tables of this report hold the same information.</desc>\n",
        "<defs>",
    ]
    for name in ("arrow", "arrow-cycle", "arrow-violation"):
        out.append(
            f'<marker id="{name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" '
            f'markerHeight="9" markerUnits="userSpaceOnUse" orient="auto">'
            f'<path class="{name}" d="M0 0L10 5L0 10z"/></marker>'
        )
    out.append("</defs>\n")

    # Config layers: a band behind each row. Its name is drawn after the
    # arrows (below), so no arrow can cover it.
    names = []
    for (name, _), top in zip(pm.rows or (), layout.row_tops):
        out.append(
            f'<rect class="band" x="4" y="{top - 6}" width="{w - 8}" '
            f'height="{LABEL_HEIGHT + NODE_HEIGHT + 14}" rx="4"/>\n'
        )
        names.append(f'<text class="band-name" x="{MARGIN_X}" y="{top + 12}">{_e(name)}</text>\n')

    # Plain arrows first, then rule breakers, then loops, so the marked ones are
    # drawn on top. Their labels are placed first, so they get the best spots.
    def weight(route: Route) -> tuple[int, str, str]:
        arrow = arrows[(route.source, route.target)]
        return (2 if arrow.cycle else 1 if arrow.violation else 0, route.source, route.target)

    ordered = sorted(c.routes, key=weight)
    texts = {
        (a.source, a.target): str(len(a.edges)) + (" (cycle)" if a.cycle else "") for a in pm.edges
    }
    widths = {edge: _label_width(text) for edge, text in texts.items()}
    spots = place_labels(layout, list(reversed(ordered)), widths)
    labels = []
    for route in ordered:
        arrow = arrows[(route.source, route.target)]
        css = "edge" + (" cycle" if arrow.cycle else "") + (" violation" if arrow.violation else "")
        marker = "arrow-cycle" if arrow.cycle else "arrow-violation" if arrow.violation else "arrow"
        dash = ' stroke-dasharray="6 4"' if arrow.violation else ""
        a, b = node_by_id[route.source], node_by_id[route.target]
        count = _count(len(arrow.edges), "dependency", "dependencies")
        notes = (", part of a loop between packages" if arrow.cycle else "") + (
            ", breaks a rule" if arrow.violation else ""
        )
        out.append(
            f'<g class="{css}" data-source="{route.source}" data-target="{route.target}">'
            f"<title>{_e(a.label)} -&gt; {_e(b.label)}: {count}{notes}</title>"
            f'<path d="{route.path}"{dash} marker-end="url(#{marker})"/></g>\n'
        )
        edge = (route.source, route.target)
        x, y = spots[edge]
        width = widths[edge]
        label_css = "edge-label" + (" cycle" if arrow.cycle else "") + (" violation" if arrow.violation else "")
        labels.append(
            f'<g class="{label_css}" data-source="{route.source}" data-target="{route.target}">'
            f'<rect x="{x - width // 2}" y="{y - 8}" width="{width}" height="16" rx="2"/>'
            f'<text x="{x}" y="{y}" text-anchor="middle" '
            f'dominant-baseline="central">{_e(texts[edge])}</text></g>\n'
        )
    out += labels
    out += names

    for node in pm.nodes:
        box = layout.boxes[node.id]
        modules = _count(len(node.members), "module")
        out.append(
            f'<g class="node" id="node-{node.id}" data-node="{node.id}">'
            f"<title>{_e(node.label)}: {modules}</title>"
            f'<rect class="ring" x="{box.x - 4}" y="{box.y - 4}" width="{box.width + 8}" '
            f'height="{box.height + 8}" rx="5"/>'
            f'<rect class="box" x="{box.x}" y="{box.y}" width="{box.width}" height="{box.height}" rx="3"/>'
            f'<text x="{box.center}" y="{box.y + box.height // 2}" text-anchor="middle" '
            f'dominant-baseline="central"{_fit(node.label, box.width)}>{_e(_short(node.label))}</text></g>\n'
        )
    out.append("</svg>\n")
    return "".join(out)


def _modules(c: _Context) -> str:
    by_path = {module.path: module for module in c.modules}
    imports_in: Counter[tuple[str, str]] = Counter()
    imports_out: Counter[tuple[str, str]] = Counter()
    for edge in counted_edges(c.edges):
        language = _language(edge, by_path)
        imports_out[(language, edge.source)] += 1
        imports_in[(language, edge.target)] += 1

    head = (
        "<thead><tr>"
        '<th scope="col" data-sort="text" aria-sort="ascending">Id</th>'
        '<th scope="col" data-sort="text">Language</th>'
        '<th scope="col" data-sort="text">Path</th>'
        '<th scope="col" data-sort="number" class="num">Imports in</th>'
        '<th scope="col" data-sort="number" class="num">Imports out</th>'
        "</tr></thead>\n"
    )
    rows = "".join(
        f"<tr><td><code>{_name(m.id)}</code></td><td>{_title(m.language)}</td>"
        f"<td><code>{_name(m.path)}</code></td>"
        f'<td class="num">{imports_in[(m.language, m.id)]}</td>'
        f'<td class="num">{imports_out[(m.language, m.id)]}</td></tr>\n'
        for m in c.modules
    )
    intro = (
        "<p>Imports in and out count dependencies between modules of this project "
        "(local imports and same-package uses), as in the map. "
        "Select a column header to sort.</p>\n"
        f'<p id="modules-status" class="muted" aria-live="polite"></p>\n'
    )
    table = _table("modules-h", head, f"<tbody>\n{rows}</tbody>\n", table_id="modules-table", sortable=True)
    return _section("modules", "Modules", intro + table)


def _problems(c: _Context) -> str:
    parts = ["<p>What RepoLens could not understand. Unresolved imports point into this project, "
             "but to a module that does not exist.</p>\n"]

    parts.append('<h3 id="unresolved-h">Unresolved imports</h3>\n')
    unresolved = [e for e in c.edges if e.classification is ImportClass.UNRESOLVED]
    if unresolved:
        rows = "".join(f"<tr>{_edge_cells(e)}</tr>\n" for e in unresolved)
        parts.append(_table("unresolved-h", _head(["Dependency", "Location", "Evidence"]), f"<tbody>{rows}</tbody>"))
    else:
        parts.append("<p>None.</p>\n")

    parts.append('<h3 id="errors-h">Files with errors</h3>\n')
    if c.result.errors:
        errors = sorted(c.result.errors, key=lambda e: (e.file, e.line is not None, e.line or 0, e.type))
        rows = "".join(
            f"<tr><td><code>{_name(e.file)}</code></td>"
            f'<td class="num">{"not known" if e.line is None else e.line}</td>'
            f"<td>{_e(e.type)}</td></tr>\n"
            for e in errors
        )
        head = '<thead><tr><th scope="col">File</th><th scope="col" class="num">Line</th><th scope="col">Type</th></tr></thead>\n'
        parts.append(_table("errors-h", head, f"<tbody>{rows}</tbody>"))
    else:
        parts.append("<p>None.</p>\n")

    parts.append('<h3 id="observations-h">Observations</h3>\n')
    if c.result.observations:
        observations = sorted(c.result.observations, key=lambda o: (o.file, o.line, o.reason, o.text))
        rows = "".join(
            f"<tr><td><code>{_name(o.file)}:{o.line}</code></td><td>{_e(o.reason)}</td>"
            f'<td><code class="evidence">{_e(o.text)}</code></td></tr>\n'
            for o in observations
        )
        parts.append(_table("observations-h", _head(["Location", "Reason", "Text"]), f"<tbody>{rows}</tbody>"))
    else:
        parts.append("<p>None.</p>\n")
    return _section("problems", "Problems", "".join(parts))


# --- data for the script ---------------------------------------------------


def _data(c: _Context) -> dict[str, Any]:
    status = None
    if c.comparison is not None and c.result.violations is not None:
        new = set(c.comparison.new)
        status = [
            "new" if v in new else "known"
            for v in sorted(c.result.violations, key=violation_sort_key)
        ]
    drawn = c.layout is not None
    pm = c.package_map
    return {
        "scan": to_dict(c.result),
        "violation_status": status,
        "map": {
            "drawn": drawn,
            "nodes": [
                {
                    "id": n.id,
                    "label": n.label,
                    "language": n.language,
                    "package": n.package,
                    "layer": n.layer,
                    "members": list(n.members),
                    "in": list(n.incoming),
                    "out": list(n.outgoing),
                    "inside": list(n.inside),
                }
                for n in pm.nodes
            ]
            if drawn
            else [],
            "edges": [
                {
                    "source": a.source,
                    "target": a.target,
                    "edges": list(a.edges),
                    "cycle": a.cycle,
                    "violation": a.violation,
                }
                for a in pm.edges
            ]
            if drawn
            else [],
        },
    }


def embed_json(data: Any) -> str:
    """JSON that is safe inside <script type="application/json">.

    "<", ">" and "&" only appear inside JSON strings, where \\u003c and the
    others mean exactly the same, so the data is unchanged. But no "</script>"
    or "<!--" can appear, so the browser cannot end the element early.
    """
    text = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _page(folder: str, body: str, data: dict[str, Any]) -> str:
    template = _resource("report.html")
    css = _resource("report.css")
    script = _resource("report.js")
    # The policy allows exactly this style and this script (by their hash) and
    # nothing else: no requests, no other scripts, no forms.
    policy = (
        "default-src 'none'; img-src data:; "
        f"style-src '{_hash(css)}'; script-src '{_hash(script)}'; "
        "base-uri 'none'; form-action 'none'"
    )
    values = {
        "policy": policy,
        "version": _e(__version__),
        "title": f"RepoLens report: {_e(folder)}",
        "css": css,
        "body": body,
        "data": embed_json(data),
        "script": script,
    }
    # One pass over the template only: text from the code that happens to
    # look like a placeholder is never replaced.
    return re.sub(r"@@([a-z]+)@@", lambda m: values[m.group(1)], template)


def _resource(name: str) -> str:
    return resources.files("repolens").joinpath("templates").joinpath(name).read_text(encoding="utf-8")


def _hash(text: str) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return "sha256-" + base64.b64encode(digest).decode("ascii")


# --- small helpers ----------------------------------------------------------


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _name(text: str) -> str:
    """A module id or path, escaped, that may wrap only after a "." or a "/".

    <wbr> marks where a line may break; it adds no character, so copying the
    text gives the name exactly as it is.
    """
    return re.sub(r"([./])", r"\1<wbr>", _e(text))


def _section(anchor: str, title: str, content: str) -> str:
    return (
        f'<section id="{anchor}" aria-labelledby="{anchor}-h">\n'
        f'<h2 id="{anchor}-h">{title}</h2>\n{content}</section>\n'
    )


def _head(names: Sequence[str]) -> str:
    cells = "".join(f'<th scope="col">{name}</th>' for name in names)
    return f"<thead><tr>{cells}</tr></thead>\n"


def _table(
    heading: str,
    head: str,
    body: str,
    grouped: bool = False,
    table_id: str = "",
    sortable: bool = False,
) -> str:
    classes = " ".join(name for name, on in (("grouped", grouped), ("sortable", sortable)) if on)
    attributes = (f' id="{table_id}"' if table_id else "") + (f' class="{classes}"' if classes else "")
    return (
        f'<div class="table-wrap" role="region" aria-labelledby="{heading}" tabindex="0">\n'
        f'<table{attributes} aria-labelledby="{heading}">\n{head}{body}</table>\n</div>\n'
    )


def _edge_cells(edge: Edge) -> str:
    kind = "" if edge.kind is EdgeKind.IMPORT else f' <span class="muted">[{_e(edge.kind.value)}]</span>'
    return (
        f"<td><code>{_name(edge.source)}</code> {ARROW_HTML} <code>{_name(edge.target)}</code>{kind}</td>"
        f"<td><code>{_name(edge.evidence.file)}:{edge.evidence.line}</code></td>"
        f'<td><code class="evidence">{_e(edge.evidence.text)}</code></td>'
    )


def _language(edge: Edge, by_path: dict[str, Module]) -> str:
    """The language of a dependency is that of the file it was found in."""
    module = by_path.get(edge.evidence.file)
    if module is not None:
        return module.language
    return "java" if edge.evidence.file.endswith(".java") else "python"


def _label_width(text: str) -> int:
    return len(text) * 7 + 8  # 11px monospace, plus a little room on both sides


def _text_width(text: str) -> int:
    """The estimated width of a box label: 7.5px a character, 15px a wide one."""
    columns = sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)
    return (columns * 15 + 1) // 2


def _box_width(label: str) -> int:
    return min(MAX_BOX_WIDTH, BOX_PADDING + _text_width(_short(label)))


def _fit(label: str, box_width: int) -> str:
    """textLength for a label estimated wider than the room inside its box, else nothing.

    textLength sets the drawn width exactly, in any font. It is left out where
    the label fits, so those labels keep the font's own spacing. With the
    estimate above, ASCII labels always fit: only long labels with wide
    characters get it.
    """
    room = box_width - BOX_PADDING
    if _text_width(_short(label)) <= room:
        return ""
    return f' textLength="{room}" lengthAdjust="spacingAndGlyphs"'


def _short(label: str) -> str:
    """Long names keep their end, which is the most specific part."""
    return label if len(label) <= MAX_LABEL else "..." + label[-(MAX_LABEL - 3):]


def _title(language: str) -> str:
    return {"python": "Python", "java": "Java"}.get(language, language)


def _count(number: int, noun: str, plural: str = "") -> str:
    return f"{number} {noun if number == 1 else plural or noun + 's'}"
