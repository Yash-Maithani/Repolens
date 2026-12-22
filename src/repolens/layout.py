"""Where each box of the dependency map goes (SPEC.md section 7e).

The layout is computed here in Python, not in the browser, so the same graph
always gives the same picture, and every step can be tested. It follows the
classic layered drawing method (Sugiyama) in four steps:

1. Collapse loops. Nodes that reach each other (a strongly connected
   component, see graph.py) are treated as one block, so what is left has
   no loops and every arrow can point down.
2. Rows by longest path. A block that depends on nothing goes in the bottom
   row. Every other block goes one row above the highest block it depends
   on. The members of a block share its row.
3. Order inside a row by barycenter: a node moves towards the average
   position of its neighbours in the rows already placed. Ties are broken by
   the sorted ids, so the result never depends on input order. Members of a
   block stay next to each other. An arrow that skips rows gets a waypoint
   in every row it crosses; waypoints are ordered like nodes, so the arrow
   goes around the boxes in that row instead of through them.
   Then neighbours in a row change places wherever that removes crossings
   (transpose), which the averages alone do not always find.
4. Coordinates: rows are centered, and each arrow gets its own start and end
   point (port) on the box, so arrowheads do not pile up. Each arrow's label
   goes on its curve, at the first spot that is clear of boxes and labels.

With a config, the rows are given (one per repolens.yml layer) and only
steps 3 and 4 run. docs/how-it-works.md walks through a 5-node example.

All coordinates are integers and every average is an exact fraction, so no
rounding can differ between machines.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

from repolens.graph import strongly_connected_components

NODE_HEIGHT = 32
GAP_X = 24  # between two boxes in a row
GAP_Y = 80  # between two rows: room for curves and their labels
MARGIN_X = 24
MARGIN_Y = 40  # room for the curves between neighbours in the top and bottom row
LABEL_HEIGHT = 24  # above the boxes of a row, when rows have names
MIN_LABELLED_WIDTH = 240  # so a row name always fits
WAYPOINT_WIDTH = 16  # the room an arrow takes in a row it crosses
ROUNDS = 4  # barycenter rounds (each one goes down, then up); stops early when stable

Point = tuple[int, int]
Curve = tuple[Point, Point, Point, Point]  # a cubic Bezier curve: start, two control points, end


@dataclass(frozen=True)
class Box:
    id: str
    row: int
    x: int  # left edge
    y: int  # top edge
    width: int
    height: int

    @property
    def center(self) -> int:
        return self.x + self.width // 2


@dataclass(frozen=True)
class Layout:
    rows: tuple[tuple[str, ...], ...]  # node ids per row, top row first, left to right
    boxes: Mapping[str, Box]
    waypoints: Mapping[tuple[str, str], tuple[Box, ...]]  # per arrow that skips rows, in order
    row_tops: tuple[int, ...]  # y where each row starts (its name, if any, is drawn there)
    width: int
    height: int


@dataclass(frozen=True)
class Route:
    """The line of one arrow: one or more cubic Bezier curves, end to end."""

    source: str
    target: str
    curves: tuple[Curve, ...]

    @property
    def path(self) -> str:
        """SVG path data, for example "M10 20 C10 60 40 60 40 100"."""
        x, y = self.curves[0][0]
        parts = [f"M{x} {y}"]
        for _, (x1, y1), (x2, y2), (x3, y3) in self.curves:
            parts.append(f"C{x1} {y1} {x2} {y2} {x3} {y3}")
        return " ".join(parts)

    def label_spots(self) -> Iterator[Point]:
        """Places for the label, best first: the middle curve first, then its neighbours."""
        middle = len(self.curves) // 2
        order = sorted(range(len(self.curves)), key=lambda n: (abs(n - middle), n))
        for number in order:
            for t in LABEL_SPOTS:
                yield point_on(self.curves[number], t)


# Where a label may go on a curve, in the order they are tried: the middle
# first, then further out.
LABEL_SPOTS = tuple(Fraction(n, 16) for n in (8, 6, 10, 4, 12, 3, 13))
LABEL_HEIGHT_PX = 16


def point_on(curve: Curve, t: Fraction) -> Point:
    """The point at t (0 = start, 1 = end) on a cubic Bezier curve, rounded to whole pixels."""
    weights = ((1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t**2, t**3)
    x = sum((w * px for w, (px, _) in zip(weights, curve)), Fraction(0))
    y = sum((w * py for w, (_, py) in zip(weights, curve)), Fraction(0))
    return round(x), round(y)


def blocks(nodes: Iterable[str], edges: Iterable[tuple[str, str]]) -> dict[str, str]:
    """Return {node: its block}. A block is named after its smallest node id.

    A block is a strongly connected component: a node on its own, or every
    node of a loop.
    """
    block_of: dict[str, str] = {}
    for component in strongly_connected_components(_graph(nodes, edges)):
        name = min(component)
        for node in component:
            block_of[node] = name
    return block_of


def longest_path_rows(nodes: Iterable[str], edges: Iterable[tuple[str, str]]) -> dict[str, int]:
    """Return {node: its height}: 0 for the bottom row, which depends on nothing.

    Tarjan's algorithm finishes a component only after every component it
    can reach, so the components come out in the right order: when one is
    handled, the height of everything it depends on is already known.
    """
    graph = _graph(nodes, edges)
    component_of: dict[str, int] = {}
    height: list[int] = []
    for number, component in enumerate(strongly_connected_components(graph)):
        for node in component:
            component_of[node] = number
        below = [
            height[component_of[target]]
            for node in component
            for target in graph[node]
            if component_of[target] != number  # an arrow inside the loop is not "below"
        ]
        height.append(max(below) + 1 if below else 0)
    return {node: height[component_of[node]] for node in graph}


def order_rows(
    rows: Sequence[Sequence[str]], edges: Iterable[tuple[str, str]], block_of: Mapping[str, str]
) -> list[list[str]]:
    """Order the nodes of each row by the barycenter of their neighbours."""
    neighbours: dict[str, set[str]] = {node: set() for row in rows for node in row}
    for source, target in edges:
        if source != target:
            neighbours[source].add(target)
            neighbours[target].add(source)
    row_of = {node: number for number, row in enumerate(rows) for node in row}

    # Start from sorted ids, with the members of a block together.
    ordered = [sorted(row, key=lambda n: (block_of[n], n)) for row in rows]
    position: dict[str, Fraction] = {}
    for row in ordered:
        _place(row, position)

    for _ in range(ROUNDS):
        changed = False
        down = range(1, len(ordered))  # each row looks at the rows above it
        up = range(len(ordered) - 2, -1, -1)  # then each row looks at the rows below it
        for number, looks_up in [(n, True) for n in down] + [(n, False) for n in up]:
            row = ordered[number]
            center: dict[str, Fraction] = {}
            for node in row:
                placed = [
                    position[m]
                    for m in neighbours[node]
                    if (row_of[m] < number if looks_up else row_of[m] > number)
                ]
                # Without neighbours on that side, a node keeps its place.
                center[node] = sum(placed, Fraction(0)) / len(placed) if placed else position[node]
            block_center = _block_centers(row, center, block_of)
            new = sorted(
                row,
                key=lambda n: (block_center[block_of[n]], block_of[n], center[n], n),
            )
            if new != row:
                changed = True
                ordered[number] = new
                _place(new, position)
        if not changed:
            break
    return _transpose(ordered, neighbours, row_of, block_of)


def _transpose(
    rows: list[list[str]],
    neighbours: Mapping[str, set[str]],
    row_of: Mapping[str, int],
    block_of: Mapping[str, str],
) -> list[list[str]]:
    """Swap neighbouring blocks in a row while a swap removes crossings (D97).

    Only the arrows of the two swapped blocks can cross more or less often,
    so only those are counted. A swap needs strictly fewer crossings, so the
    total always goes down and the loop ends. Rows and blocks are visited in
    a fixed order, so the result is the same every time.
    """
    index = {node: number for row in rows for number, node in enumerate(row)}

    def ends(block: list[str], row: int) -> list[int]:
        """Where the arrows between this block and the given row end, sorted."""
        return sorted(index[m] for node in block for m in neighbours[node] if row_of[m] == row)

    changed = True
    while changed:
        changed = False
        for number, row in enumerate(rows):
            members: dict[str, list[str]] = {}
            for node in row:  # the members of a block are next to each other
                members.setdefault(block_of[node], []).append(node)
            order = list(members.values())
            sides = [(ends(block, number - 1), ends(block, number + 1)) for block in order]
            for left in range(len(order) - 1):
                now = swapped = 0
                for a, b in zip(sides[left], sides[left + 1]):
                    now += sum(bisect_left(b, x) for x in a)  # b ends left of a: they cross
                    swapped += sum(len(b) - bisect_right(b, x) for x in a)
                if swapped < now:
                    order[left], order[left + 1] = order[left + 1], order[left]
                    sides[left], sides[left + 1] = sides[left + 1], sides[left]
                    changed = True
            rows[number] = [node for block in order for node in block]
            for position, node in enumerate(rows[number]):
                index[node] = position
    return rows


def compute_layout(
    nodes: Iterable[str],
    edges: Iterable[tuple[str, str]],
    widths: Mapping[str, int],
    groups: Sequence[Sequence[str]] | None = None,
) -> Layout:
    """Place every node. Without groups, rows come from the longest path.

    groups: the rows to use instead, top first (one per config layer). Rows
    then get room for their name above the boxes.
    """
    node_list = sorted(set(nodes))
    edge_list = sorted({(s, t) for s, t in edges if s != t})
    block_of = blocks(node_list, edge_list)

    if groups is None:
        height = longest_path_rows(node_list, edge_list)
        top = max(height.values(), default=0)
        rows: list[list[str]] = [[] for _ in range(top + 1)]
        for node in node_list:
            rows[top - height[node]].append(node)  # the bottom row is drawn last
        label = 0
    else:
        rows = [list(group) for group in groups]
        label = LABEL_HEIGHT

    # Waypoints: an arrow from row 0 to row 3 gets one in rows 1 and 2, and
    # the arrow is replaced by a chain of short arrows through them.
    row_of = {node: number for number, row in enumerate(rows) for node in row}
    chains: dict[tuple[str, str], list[str]] = {}
    short_edges: list[tuple[str, str]] = []
    all_widths = dict(widths)
    for source, target in edge_list:
        a, b = row_of[source], row_of[target]
        if abs(a - b) <= 1:
            short_edges.append((source, target))
            continue
        step = 1 if b > a else -1
        chain = [source]
        for number in range(a + step, b, step):
            # "\0" cannot be in a real id, so a waypoint never has a node's name.
            waypoint = f"\0{source}\0{target}\0{number}"
            rows[number].append(waypoint)
            block_of[waypoint] = waypoint
            all_widths[waypoint] = WAYPOINT_WIDTH
            chain.append(waypoint)
        chain.append(target)
        chains[(source, target)] = chain
        short_edges.extend(zip(chain, chain[1:]))

    rows = order_rows(rows, short_edges, block_of)

    row_widths = [sum(all_widths[n] for n in row) + GAP_X * max(len(row) - 1, 0) for row in rows]
    content = max(row_widths, default=0)
    if groups is not None:
        content = max(content, MIN_LABELLED_WIDTH)
    pitch = label + NODE_HEIGHT + GAP_Y

    placed: dict[str, Box] = {}
    row_tops: list[int] = []
    for number, row in enumerate(rows):
        top_y = MARGIN_Y + number * pitch
        row_tops.append(top_y)
        x = MARGIN_X + (content - row_widths[number]) // 2  # centered
        for node in row:
            placed[node] = Box(node, number, x, top_y + label, all_widths[node], NODE_HEIGHT)
            x += all_widths[node] + GAP_X

    total_height = 2 * MARGIN_Y + len(rows) * pitch - GAP_Y if rows else 2 * MARGIN_Y
    return Layout(
        rows=tuple(tuple(n for n in row if not n.startswith("\0")) for row in rows),
        boxes={node: placed[node] for node in node_list},
        waypoints={edge: tuple(placed[n] for n in chain[1:-1]) for edge, chain in chains.items()},
        row_tops=tuple(row_tops),
        width=content + 2 * MARGIN_X,
        height=total_height,
    )


def route_edges(layout: Layout, edges: Iterable[tuple[str, str]]) -> list[Route]:
    """Draw each arrow from a port of its source to a port of its target.

    Arrows between rows leave the source at the side facing the target and
    pass straight through their waypoints. Arrows inside one row are arcs:
    over the boxes from left to right, under them from right to left, so two
    opposite arrows never overlap.
    """
    boxes = layout.boxes
    edge_list = sorted({(s, t) for s, t in edges if s != t})

    # Which side of each box every arrow uses, and the next box along the
    # arrow at each end (a waypoint, or the other end).
    sides: dict[tuple[str, str], tuple[str, str]] = {}
    neighbour: dict[tuple[str, str], tuple[Box, Box]] = {}
    for edge in edge_list:
        source, target = edge
        a, b = boxes[source], boxes[target]
        if a.row < b.row:
            sides[edge] = ("bottom", "top")
        elif a.row > b.row:
            sides[edge] = ("top", "bottom")
        elif a.center < b.center:
            sides[edge] = ("top", "top")
        else:
            sides[edge] = ("bottom", "bottom")
        via = layout.waypoints.get(edge, ())
        neighbour[edge] = (via[0] if via else b, via[-1] if via else a)

    # Spread the ports of one side evenly, ordered by where the arrow goes
    # next. When A and B use each other, both arrows have the same next box.
    # Then the arrow that starts at the bottom side, or ends at the top side,
    # goes first, so the pair runs side by side instead of crossing.
    attached: dict[tuple[str, str], list[tuple[int, str, int, tuple[str, str], int]]] = {}
    for edge, (source_side, target_side) in sides.items():
        source, target = edge
        after_source, before_target = neighbour[edge]
        attached.setdefault((source, source_side), []).append(
            (after_source.center, after_source.id, 0 if source_side == "bottom" else 1, edge, 0)
        )
        attached.setdefault((target, target_side), []).append(
            (before_target.center, before_target.id, 0 if target_side == "top" else 1, edge, 1)
        )
    port: dict[tuple[tuple[str, str], int], int] = {}  # (edge, 0 = start / 1 = end) -> x
    for (node, _), items in attached.items():
        box = boxes[node]
        items.sort()
        for number, (_, _, _, edge, end) in enumerate(items):
            port[(edge, end)] = box.x + box.width * (number + 1) // (len(items) + 1)

    routes: list[Route] = []
    for edge in edge_list:
        source, target = edge
        source_side, target_side = sides[edge]
        start = (port[(edge, 0)], _side_y(boxes[source], source_side))
        end = (port[(edge, 1)], _side_y(boxes[target], target_side))
        if source_side == target_side:
            sx, sy = start
            tx, ty = end
            rise = min(GAP_Y // 2, 16 + abs(tx - sx) // 8)
            if source_side == "top":
                rise = -rise
            routes.append(Route(source, target, ((start, (sx, sy + rise), (tx, ty + rise), end),)))
            continue
        # Between rows: enter each waypoint on one side, leave it on the other.
        down = source_side == "bottom"
        stops = [start]
        for box in layout.waypoints.get(edge, ()):
            near, far = (box.y, box.y + box.height) if down else (box.y + box.height, box.y)
            stops += [(box.center, near), (box.center, far)]
        stops.append(end)
        curves = tuple(_curve(a, b) for a, b in zip(stops, stops[1:]))
        routes.append(Route(source, target, curves))
    return routes


def place_labels(
    layout: Layout, routes: Sequence[Route], widths: Mapping[tuple[str, str], int]
) -> dict[tuple[str, str], Point]:
    """Return the center of each arrow's label: on its line, clear of boxes and other labels.

    Each label takes the first of its route's label_spots() that overlaps no
    box and no label placed before it. If every spot is taken, it goes on the
    first spot. Labels are placed in the order of the routes.
    """
    taken = [(b.x - 2, b.y - 2, b.x + b.width + 2, b.y + b.height + 2) for b in layout.boxes.values()]
    placed: dict[tuple[str, str], Point] = {}
    for route in routes:
        edge = (route.source, route.target)
        width = widths[edge]
        spots = list(route.label_spots())
        chosen = spots[0]
        for x, y in spots:
            if not any(_overlaps(_label_rect(x, y, width), other) for other in taken):
                chosen = (x, y)
                break
        placed[edge] = chosen
        taken.append(_label_rect(*chosen, width))
    return placed


def _curve(start: Point, end: Point) -> Curve:
    """A curve that leaves and arrives vertically, so arrowheads point straight."""
    (sx, sy), (tx, ty) = start, end
    bend = (ty - sy) // 2
    return (start, (sx, sy + bend), (tx, ty - bend), end)


def _graph(nodes: Iterable[str], edges: Iterable[tuple[str, str]]) -> dict[str, list[str]]:
    """{node: sorted targets}, with every node as a key, in sorted order (as graph.build_graph)."""
    targets: dict[str, set[str]] = {node: set() for node in nodes}
    for source, target in edges:
        targets.setdefault(source, set()).add(target)
        targets.setdefault(target, set())
    return {node: sorted(targets[node]) for node in sorted(targets)}


def _place(row: Sequence[str], position: dict[str, Fraction]) -> None:
    """Positions relative to the middle of the row: -1/2 and 1/2 for a row of two.

    Rows are drawn centered, so these numbers can be compared between rows
    of different lengths.
    """
    for number, node in enumerate(row):
        position[node] = Fraction(2 * number - (len(row) - 1), 2)


def _block_centers(
    row: Sequence[str], center: Mapping[str, Fraction], block_of: Mapping[str, str]
) -> dict[str, Fraction]:
    members: dict[str, list[Fraction]] = {}
    for node in row:
        members.setdefault(block_of[node], []).append(center[node])
    return {block: sum(values, Fraction(0)) / len(values) for block, values in members.items()}


def _side_y(box: Box, side: str) -> int:
    return box.y if side == "top" else box.y + box.height


def _label_rect(x: int, y: int, width: int) -> tuple[int, int, int, int]:
    half = LABEL_HEIGHT_PX // 2
    return (x - width // 2, y - half, x - width // 2 + width, y + half)


def _overlaps(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
