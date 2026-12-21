"""The layout of the dependency map (layout.py, SPEC.md section 7e)."""

from __future__ import annotations

import random

from repolens.layout import blocks, compute_layout, longest_path_rows, place_labels, route_edges

# The 5-package example of docs/how-it-works.md: db and catalog use each other.
EXAMPLE_NODES = ["api", "billing", "catalog", "db", "web"]
EXAMPLE_EDGES = [
    ("web", "catalog"),
    ("web", "billing"),
    ("api", "billing"),
    ("billing", "db"),
    ("catalog", "db"),
    ("db", "catalog"),
]
EXAMPLE_WIDTHS = {node: 24 + 8 * len(node) for node in EXAMPLE_NODES}


def test_layout_of_a_known_small_graph() -> None:
    # Step 1: the loop is one block, named after its smallest id.
    assert blocks(EXAMPLE_NODES, EXAMPLE_EDGES) == {
        "api": "api", "billing": "billing", "catalog": "catalog", "db": "catalog", "web": "web"
    }
    # Step 2: heights by longest path, 0 = depends on nothing outside its block.
    assert longest_path_rows(EXAMPLE_NODES, EXAMPLE_EDGES) == {
        "api": 2, "billing": 1, "catalog": 0, "db": 0, "web": 2
    }
    layout = compute_layout(EXAMPLE_NODES, EXAMPLE_EDGES, EXAMPLE_WIDTHS)
    # Step 3: db moves under billing, catalog under web (through a waypoint).
    assert layout.rows == (("api", "web"), ("billing",), ("db", "catalog"))
    [waypoint] = layout.waypoints[("web", "catalog")]
    assert waypoint.row == 1 and waypoint.x > layout.boxes["billing"].x
    assert list(layout.waypoints) == [("web", "catalog")]  # only that arrow skips a row
    # Step 4: whole-pixel coordinates.
    assert (layout.boxes["billing"].x, layout.boxes["billing"].y) == (36, 152)
    assert (layout.width, layout.height) == (192, 336)


def test_layout_gives_the_same_coordinates_every_time() -> None:
    expected = compute_layout(EXAMPLE_NODES, EXAMPLE_EDGES, EXAMPLE_WIDTHS)
    expected_routes = route_edges(expected, EXAMPLE_EDGES)
    shuffler = random.Random(6)
    for _ in range(20):
        nodes, edges = EXAMPLE_NODES[:], EXAMPLE_EDGES[:]
        shuffler.shuffle(nodes)
        shuffler.shuffle(edges)
        layout = compute_layout(nodes, edges, EXAMPLE_WIDTHS)
        assert layout == expected
        assert route_edges(layout, edges) == expected_routes


def test_an_arrow_that_skips_a_row_goes_around_the_box_in_it() -> None:
    # As in tests/fixtures/rules_project: controller -> repository skips the
    # service row, so it gets a waypoint beside the service box, never in it.
    nodes = ["c", "s", "r"]
    edges = [("c", "r"), ("c", "s"), ("s", "r"), ("r", "s")]
    layout = compute_layout(nodes, edges, {"c": 100, "s": 100, "r": 100}, [["c"], ["s"], ["r"]])
    [waypoint] = layout.waypoints[("c", "r")]
    service = layout.boxes["s"]
    assert waypoint.row == service.row
    assert waypoint.x + waypoint.width <= service.x or waypoint.x >= service.x + service.width
    # Its line goes straight down through the waypoint.
    [route] = [r for r in route_edges(layout, edges) if (r.source, r.target) == ("c", "r")]
    assert len(route.curves) == 3
    assert route.curves[1][0] == (waypoint.center, waypoint.y)
    assert route.curves[1][3] == (waypoint.center, waypoint.y + waypoint.height)


def test_labels_avoid_boxes_and_each_other() -> None:
    nodes = ["c", "s", "r"]
    edges = [("c", "r"), ("c", "s"), ("s", "r"), ("r", "s")]
    layout = compute_layout(nodes, edges, {"c": 100, "s": 100, "r": 100}, [["c"], ["s"], ["r"]])
    routes = route_edges(layout, edges)
    spots = place_labels(layout, routes, {edge: 60 for edge in edges})
    rects = [(x - 30, y - 8, x + 30, y + 8) for x, y in spots.values()]
    boxes = [(b.x, b.y, b.x + b.width, b.y + b.height) for b in layout.boxes.values()]

    def overlap(a: tuple[int, ...], b: tuple[int, ...]) -> bool:
        return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]

    for number, rect in enumerate(rects):
        assert not any(overlap(rect, box) for box in boxes)
        assert not any(overlap(rect, other) for other in rects[number + 1:])
