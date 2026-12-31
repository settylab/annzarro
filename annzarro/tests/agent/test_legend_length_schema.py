"""Entries, at most (``legendMax``, 0.9.6) as the agent layer reads it: a whole number from 1 to 500, or the word "all".

The page stores "all" (the All tick) and reads it in every plot that has the option: the Cell Plot and Gene Plot (default "all"),
the Cell Count Plot and the Cell-Gene Plot (defaults 25 and 20). The schema says so with ``orValues`` on the option, and every
reader of a number option (check, the view form, the Markdown schema) takes those words as the page does."""
from annzarro.agent import check
from annzarro.agent.schema import panel_schema, panel_schema_markdown
from annzarro.server.agent import view_form

# where each plot keeps the option in its configuration
WHERE = {"cell-plot": ("legendMax",), "gene-plot": ("legendMax",), "cell-count": ("look", "legendMax"), "cell-gene": ("look", "legendMax")}


def _config(ptype, value):
    path = WHERE[ptype]
    cfg = {"id": f"{ptype}-a"}
    inner = cfg
    for part in path[:-1]:
        inner = inner.setdefault(part, {})
    inner[path[-1]] = value
    return cfg


def _findings(ptype, value):
    pid = f"{ptype}-a"
    doc = {"name": "t", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": pid}], "controlState": {},
                                                    "panelConfigs": {pid: _config(ptype, value)}}}}
    return {(f["level"], f["code"]) for f in check.check_document(doc).findings if f.get("path", "").endswith("/legendMax")}


def _option(ptype):
    key = ".".join(WHERE[ptype])
    return next(o for o in panel_schema()["panelTypes"][ptype]["look"]["options"] if o["key"] == key)


def test_the_schema_declares_entries_at_most_with_the_word_all_on_every_plot_that_has_it():
    for ptype in WHERE:
        opt = _option(ptype)
        assert (opt["kind"], opt["min"], opt["max"], opt.get("orValues")) == ("number", 1, 500, ["all"]), (ptype, opt)
    assert _option("cell-plot")["default"] == "all" and _option("gene-plot")["default"] == "all"
    assert _option("cell-count")["default"] == 25 and _option("cell-gene")["default"] == 20


def test_check_takes_all_and_a_number_and_refuses_what_the_page_ignores():
    for ptype in WHERE:
        assert _findings(ptype, "all") == set(), ptype
        assert _findings(ptype, 10) == set(), ptype
        assert _findings(ptype, "All") == {("error", "wrong_type")}, ptype      # the page stores the word in lower case only
        assert _findings(ptype, "foo") == {("error", "wrong_type")}, ptype
        assert _findings(ptype, 0) == {("error", "out_of_range")}, ptype


def test_the_view_form_keeps_all_and_drops_another_word():
    for ptype in WHERE:
        kept = view_form.normal({"layout": {"panelConfigs": {f"{ptype}-a": _config(ptype, "all")}}}, None)[0]["layout"]["panelConfigs"][f"{ptype}-a"]
        assert kept == _config(ptype, "all"), (ptype, kept)
        dropped = view_form.normal({"layout": {"panelConfigs": {f"{ptype}-a": _config(ptype, "foo")}}}, None)[0]["layout"]["panelConfigs"][f"{ptype}-a"]
        assert "legendMax" not in str(dropped), (ptype, dropped)


def test_the_markdown_schema_names_the_word_beside_the_range():
    for ptype in WHERE:
        row = next(line for line in panel_schema_markdown(ptype).splitlines() if line.startswith(f"| `{'.'.join(WHERE[ptype])}` |"))
        assert '1..500, or "all"' in row, row
