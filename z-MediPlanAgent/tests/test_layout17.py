"""A different footprint must come from a different attachment or circulation decision."""

from copy import deepcopy

from experiments.layout12.commissions import questions
from tools.layout16.analyst import program
from tools.layout17.grow import search
from tools.layout17.topology import intent


def test_ledger_and_search_do_not_use_mode_labels():
    raw = questions()["Campus"]
    c = program(raw)
    before = deepcopy(c)
    graph = intent(c)
    assert c == before
    assert set(graph["clinical"]) == set(c["vertical"]["1"])
    assert graph["links"]["Z02/Z14"] > 0
    results = search(c, graph, budget=12)
    assert results and len({item["signature"] for item in results}) >= 2
    assert all(set(item["order"]) == set(graph["parts"]) for item in results)
