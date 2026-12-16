"""The ordering core of the element graph (``annzarro.agent.plotspec.graph.order``; design-0100-plot-spec.md sections 5 and 7, test 4).

Four groups: the four rows of section 5's case table as hand-written element lists; the page's own verdicts on loops
(``annzarro/tests/data/reference_cycle_vectors.json``, written by ``annzarro/tests/js/reference-cycle-vectors.test.mjs``); the properties of
the ordering (stable under a reordering of input, ties by position, fast); and what cannot be ordered (a loop, a self-edge, two loops, what
follows a loop, what is unresolved).
"""
import json
import random
import time
from pathlib import Path

import pytest

from annzarro.agent.plotspec.graph import order

VECTORS = Path(__file__).resolve().parents[2] / "data" / "reference_cycle_vectors.json"

# ------------------------------------------------------------------------------------------------ section 5: D1 and D2

SUBSET = "view#subset"


def d1(filtered):
    """D1: Cell Table A's rows make Grouping B; A shows B as a column (and, when ``filtered``, filters on it)."""
    a, b = "cell-table-a", "cell-grouping-b"
    nodes = [SUBSET, f"{a}#filter", f"{a}#column:{b}", f"{a}#draw", f"{b}#factor:0", f"{b}#groups"]
    edges = [(SUBSET, f"{a}#filter", "rows"), (f"{a}#filter", f"{b}#factor:0", "filter"), (f"{b}#factor:0", f"{b}#groups", "groups"),
             (f"{b}#groups", f"{a}#column:{b}", "groups"), (f"{a}#column:{b}", f"{a}#draw", "rows"), (f"{a}#filter", f"{a}#draw", "rows")]
    if filtered:
        edges.append((f"{a}#column:{b}", f"{a}#filter", "filter"))
    return nodes, edges


def d2(filtered):
    """D2: Gene Table A's score makes Grouping B; A shows B's statistic (and, when ``filtered``, filters on it)."""
    a, b = "gene-table-a", "cell-grouping-b"
    nodes = [SUBSET, f"{a}#filter", f"{a}#score", f"{a}#column:{b}", f"{a}#draw", f"{b}#factor:0", f"{b}#groups", f"{b}#stat"]
    edges = [(SUBSET, f"{a}#filter", "rows"), (SUBSET, f"{a}#score", "rows"), (f"{a}#filter", f"{a}#score", "filter"),
             (f"{a}#score", f"{b}#factor:0", "score"), (f"{b}#factor:0", f"{b}#groups", "groups"), (f"{b}#groups", f"{b}#stat", "groups"),
             (f"{b}#stat", f"{a}#column:{b}", "stat"), (f"{a}#column:{b}", f"{a}#draw", "rows"), (f"{a}#filter", f"{a}#draw", "rows")]
    if filtered:
        edges.append((f"{a}#column:{b}", f"{a}#filter", "filter"))
    return nodes, edges


def test_d1_shown_orders_with_the_table_twice():
    got = order(*d1(False))
    # the line the design prints, verbatim (section 5)
    assert ", ".join(got["order"]) == ("view#subset, cell-table-a#filter, cell-grouping-b#factor:0, cell-grouping-b#groups, "
                                       "cell-table-a#column:cell-grouping-b, cell-table-a#draw")
    assert got["cycles"] == []
    assert set(got["status"].values()) == {"ok"}
    assert got["blocked_by"] == {}


def test_d1_filtered_is_a_cycle_through_the_table_twice():
    got = order(*d1(True))
    assert got["cycles"] == [["cell-table-a#filter", "cell-table-a#column:cell-grouping-b", "cell-grouping-b#factor:0", "cell-grouping-b#groups"]]
    assert got["order"] == ["view#subset"]
    assert got["status"]["cell-table-a#draw"] == "blocked"
    assert got["blocked_by"] == {"cell-table-a#draw": ["cell-table-a#filter", "cell-table-a#column:cell-grouping-b"]}
    assert {n for n, s in got["status"].items() if s == "cyclic"} == set(got["cycles"][0])


def test_d2_shown_orders():
    got = order(*d2(False))
    assert got["order"] == ["view#subset", "gene-table-a#filter", "gene-table-a#score", "cell-grouping-b#factor:0", "cell-grouping-b#groups",
                            "cell-grouping-b#stat", "gene-table-a#column:cell-grouping-b", "gene-table-a#draw"]
    assert got["cycles"] == [] and set(got["status"].values()) == {"ok"}


def test_d2_filtered_is_a_true_loop():
    got = order(*d2(True))
    assert got["cycles"] == [["gene-table-a#filter", "gene-table-a#score", "gene-table-a#column:cell-grouping-b", "cell-grouping-b#factor:0",
                              "cell-grouping-b#groups", "cell-grouping-b#stat"]]
    assert got["order"] == ["view#subset"]
    assert got["status"]["gene-table-a#draw"] == "blocked"


# ------------------------------------------------------------------------------------------------ the page's verdicts

def vectors():
    return json.loads(VECTORS.read_text())


def panel_graph(entry):
    nodes = [p["id"] for p in entry["panels"]]
    edges = [(dep, panel, "depends") for panel, deps in entry["depends"].items() for dep in deps]
    return nodes, edges


def test_the_vectors_are_not_vacuous():
    sets = vectors()
    assert len(sets) >= 200
    assert sum(1 for s in sets if s["cyclic"]) * 5 >= len(sets)
    assert any(any(s["depends"].values()) and not s["cyclic"] for s in sets)
    # a panel the page calls cyclic that is not on a loop itself: it depends on one
    blocked = [s for s in sets if s["cyclic"] and len(s["cyclic"]) > len({n for c in order(*panel_graph(s))["cycles"] for n in c})]
    assert blocked


def test_every_vector_is_cyclic_exactly_where_the_page_says():
    for entry in vectors():
        nodes, edges = panel_graph(entry)
        got = order(nodes, edges)
        on_loop = {n for n, s in got["status"].items() if s == "cyclic"}
        blocked = {n for n, s in got["status"].items() if s == "blocked"}
        page = set(entry["cyclic"])
        assert on_loop <= page, entry["name"]
        assert page == on_loop | blocked, entry["name"]
        assert on_loop == {n for c in got["cycles"] for n in c}, entry["name"]
        assert not any(s == "unresolved" for s in got["status"].values())
        # what is ordered is what the page computes, in an order that respects every edge
        assert set(got["order"]) == set(nodes) - page, entry["name"]
        place = {n: i for i, n in enumerate(got["order"])}
        assert all(place[a] < place[b] for a, b, _ in edges if a in place and b in place), entry["name"]


# ------------------------------------------------------------------------------------------------ properties of the order

def test_ties_are_broken_by_position_not_by_name():
    assert order(["b", "a", "c"], [])["order"] == ["b", "a", "c"]
    # b and c are ready first; a follows c
    assert order(["b", "a", "c", "z"], [("c", "a", "x"), ("z", "c", "x")])["order"] == ["b", "z", "c", "a"]
    # a (waiting for b) is ahead of c by position, so it comes before c once b is done: a queue in order of arrival would give b, c, a
    assert order(["a", "b", "c"], [("b", "a", "x")])["order"] == ["b", "a", "c"]


def test_the_same_input_in_another_order_gives_the_same_answer():
    cases = [d1(False), d1(True), d2(False), d2(True)] + [panel_graph(e) for e in vectors()[:60]]
    rnd = random.Random(7)     # chosen
    for nodes, edges in cases:
        want = order(nodes, edges, unresolved=nodes[2:3])
        for _ in range(3):
            shuffled = list(edges) * 2           # duplicated edges change nothing either
            rnd.shuffle(shuffled)
            unresolved = list(nodes[2:3])
            assert order(nodes, shuffled, unresolved) == want
            assert json.dumps(order(nodes, shuffled, unresolved)) == json.dumps(want)


def test_the_status_and_the_blocked_map_follow_the_order_of_nodes():
    got = order(*d1(True))
    nodes, _ = d1(True)
    assert list(got["status"]) == nodes


def test_24_panels_of_8_aspects_order_in_under_50_ms():
    nodes = [f"panel-{p:02d}#aspect-{a}" for p in range(24) for a in range(8)]
    edges = [(f"panel-{p:02d}#aspect-{a}", f"panel-{p:02d}#aspect-{a + 1}", "within") for p in range(24) for a in range(7)]
    edges += [(f"panel-{p:02d}#aspect-3", f"panel-{p + 1:02d}#aspect-0", "rows") for p in range(23)]
    edges += [(f"panel-{p:02d}#aspect-7", f"panel-{p + 2:02d}#aspect-5", "groups") for p in range(22)]
    best = min(_timed(nodes, edges) for _ in range(5))
    assert best < 0.050, best
    assert len(order(nodes, edges)["order"]) == len(nodes)


def _timed(nodes, edges):
    start = time.perf_counter()
    order(nodes, edges)
    return time.perf_counter() - start


# ------------------------------------------------------------------------------------------------ what cannot be ordered

def test_a_self_edge_is_a_cycle_of_one():
    got = order(["a", "b"], [("a", "a", "x"), ("a", "b", "x")])
    assert got == {"order": [], "cycles": [["a"]], "status": {"a": "cyclic", "b": "blocked"}, "blocked_by": {"b": ["a"]}}


def test_two_separate_cycles_are_two_entries_each_in_the_order_of_nodes():
    nodes = ["e", "c", "a", "d", "b", "f"]
    edges = [("a", "b", "x"), ("b", "a", "x"), ("e", "d", "x"), ("d", "e", "x"), ("c", "f", "x")]
    got = order(nodes, edges)
    assert got["cycles"] == [["e", "d"], ["a", "b"]]
    assert got["order"] == ["c", "f"]
    # the entries follow the position of their first element, not the order in which a walk from the first node meets them
    assert order(["r", "a", "b", "c", "d"], [("r", "c", "x"), ("c", "d", "x"), ("d", "c", "x"), ("a", "b", "x"), ("b", "a", "x")])["cycles"] == [["a", "b"], ["c", "d"]]
    assert got["status"] == {"e": "cyclic", "c": "ok", "a": "cyclic", "d": "cyclic", "b": "cyclic", "f": "ok"}


def test_a_cycle_is_one_entry_not_one_per_member():
    got = order(["a", "b", "c"], [("a", "b", "x"), ("b", "c", "x"), ("c", "a", "x")])
    assert got["cycles"] == [["a", "b", "c"]]


def test_a_descendant_of_a_cycle_is_blocked_and_a_sibling_is_ok():
    nodes = ["r", "x", "y", "d", "dd", "s", "v", "w"]
    edges = [("x", "y", "x"), ("y", "x", "x"), ("x", "d", "x"), ("d", "dd", "x"), ("r", "s", "x"), ("v", "w", "x"), ("x", "w", "x")]
    got = order(nodes, edges)
    assert got["cycles"] == [["x", "y"]]
    assert got["status"] == {"r": "ok", "x": "cyclic", "y": "cyclic", "d": "blocked", "dd": "blocked", "s": "ok", "v": "ok", "w": "blocked"}
    assert got["order"] == ["r", "s", "v"]
    assert got["blocked_by"] == {"d": ["x"], "dd": ["x"], "w": ["x"]}


def test_an_unresolved_node_blocks_its_descendants_only():
    got = order(["a", "u", "b", "c"], [("a", "u", "x"), ("u", "b", "x"), ("a", "c", "x")], unresolved=["u"])
    assert got["status"] == {"a": "ok", "u": "unresolved", "b": "blocked", "c": "ok"}
    assert got["order"] == ["a", "c"]
    assert got["cycles"] == []
    assert got["blocked_by"] == {"b": ["u"]}


def test_blocked_by_names_the_nearest_ancestors_only():
    # x is cyclic, u unresolved below it, n below both: n is blocked by x (directly) and u; m only by u, as x is beyond u
    nodes = ["x", "y", "u", "n", "m"]
    edges = [("x", "y", "x"), ("y", "x", "x"), ("x", "u", "x"), ("x", "n", "x"), ("u", "n", "x"), ("u", "m", "x")]
    got = order(nodes, edges, unresolved=["u"])
    assert got["status"]["u"] == "unresolved"
    assert got["blocked_by"] == {"n": ["x", "u"], "m": ["u"]}


def test_a_node_in_a_cycle_that_is_also_unresolved_stays_cyclic():
    got = order(["a", "b"], [("a", "b", "x"), ("b", "a", "x")], unresolved=["a"])
    assert got["status"] == {"a": "cyclic", "b": "cyclic"}


def test_an_edge_or_an_unresolved_node_the_nodes_do_not_hold_is_an_error():
    with pytest.raises(ValueError):
        order(["a"], [("a", "b", "x")])
    with pytest.raises(ValueError):
        order(["a"], [], unresolved=["b"])
    with pytest.raises(ValueError):
        order(["a", "a"], [])
