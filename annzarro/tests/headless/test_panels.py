"""Panel selection, formats, sizes and file names (annzarro/headless/panels.py): decided before any browser."""
import pytest

from annzarro.headless import panels as P
from annzarro.headless.errors import InputError


def layout_doc(open_ids, closed=(), titles=None, order=None):
    titles = titles or {}
    tiles = [{"type": "tile", "id": i} for i in open_ids]
    hierarchy = [{"type": "split", "direction": "horizontal", "panes": [], "children": [
        tiles[0], {"type": "split", "direction": "vertical", "panes": [], "children": tiles[1:]}]}] if len(tiles) > 1 \
        else tiles
    configs = {i: ({"id": i, "title": titles[i]} if i in titles else {"id": i}) for i in list(open_ids) + list(closed)}
    return {"name": "S", "view": {"v": 1, "layout": {"v": 1, "hierarchy": hierarchy, "panelConfigs": configs}}}


DOC = layout_doc(["cell-plot-1", "gene-plot-1", "cell-table-1", "cell-count-1"], closed=["cell-gene-1", "gene-table-1"],
                 titles={"cell-plot-1": "UMAP by cell type", "cell-gene-1": "Closed one"})


def ids(panels):
    return [p.id for p in panels]


def test_the_panels_of_a_layout_are_open_ones_in_document_order_then_closed_ones():
    panels = P.list_panels(DOC)
    assert ids(panels) == ["cell-plot-1", "gene-plot-1", "cell-table-1", "cell-count-1", "cell-gene-1", "gene-table-1"]
    assert [p.open for p in panels] == [True, True, True, True, False, False]
    assert [p.exportable for p in panels] == [True, True, False, True, True, False]
    assert panels[0].title == "UMAP by cell type" and panels[1].title == ""
    assert panels[0].type == "cell-plot" and panels[4].type == "cell-gene"


def test_a_set_from_before_v040_lists_its_panels_with_their_own_open_flag():
    old = {"name": "Old", "panelConfigs": {
        "cell-plot-1": {"id": "cell-plot-1", "type": "cell-plot", "title": "Cell Plot", "config": {}},
        "gene-plot-1": {"id": "gene-plot-1", "type": "gene-plot", "title": "G", "config": {"active": False}},
        "sel": {"id": "sel", "type": "cell-plot", "isSelectionTile": True, "config": {}}}}
    panels = P.list_panels(old)
    assert [(p.id, p.open, p.title) for p in panels] == [("cell-plot-1", True, "Cell Plot"), ("gene-plot-1", False, "G")]


def test_garbage_in_the_document_gives_no_panels_not_an_exception():
    assert P.list_panels({}) == [] and P.list_panels({"view": 3}) == []
    assert P.list_panels({"view": {"layout": {"hierarchy": "x", "panelConfigs": []}}}) == []


def test_open_is_the_default_and_leaves_tables_in_the_skipped_list():
    selected, skipped = P.select_panels(P.list_panels(DOC))
    assert ids(selected) == ["cell-plot-1", "gene-plot-1", "cell-count-1"]
    assert skipped == [{"panel": "cell-table-1", "reason": "a cell-table has no image export"}]


def test_all_adds_the_closed_panels_that_can_be_exported():
    selected, skipped = P.select_panels(P.list_panels(DOC), "all")
    assert ids(selected) == ["cell-plot-1", "gene-plot-1", "cell-count-1", "cell-gene-1"]
    assert {s["panel"] for s in skipped} == {"cell-table-1", "gene-table-1"}


def test_ids_and_titles_select_exactly_ignoring_case_for_titles():
    panels = P.list_panels(DOC)
    assert ids(P.select_panels(panels, "gene-plot-1")[0]) == ["gene-plot-1"]
    assert ids(P.select_panels(panels, "umap BY cell TYPE")[0]) == ["cell-plot-1"]
    assert ids(P.select_panels(panels, ["cell-count-1,gene-plot-1", "closed one"])[0]) == [
        "gene-plot-1", "cell-count-1", "cell-gene-1"], "the set's order, a closed panel named is included"


def test_globs_match_ids_and_titles_and_take_every_match():
    panels = P.list_panels(DOC)
    assert ids(P.select_panels(panels, "*-plot-*")[0]) == ["cell-plot-1", "gene-plot-1"]
    assert ids(P.select_panels(panels, "umap*")[0]) == ["cell-plot-1"]
    assert ids(P.select_panels(panels, "cell-g???-1")[0]) == ["cell-gene-1"]
    assert "cell-table-1" not in ids(P.select_panels(panels, "cell-*")[0]), "a glob skips what cannot be exported"


def test_a_name_that_matches_nothing_is_an_input_error_listing_the_panels():
    with pytest.raises(InputError) as raised:
        P.select_panels(P.list_panels(DOC), "nope")
    text = str(raised.value)
    assert "matches no panel" in text and "cell-plot-1" in text and "UMAP by cell type" in text and "closed" in text


def test_a_table_named_explicitly_is_an_input_error_not_a_silent_skip():
    with pytest.raises(InputError, match="no image export: cell-table-1"):
        P.select_panels(P.list_panels(DOC), "cell-table-1")


def test_open_with_a_named_closed_panel_adds_it():
    selected, _ = P.select_panels(P.list_panels(DOC), "open,cell-gene-1")
    assert ids(selected)[-1] == "cell-gene-1" and len(selected) == 4


def test_a_set_with_nothing_to_draw_selects_nothing_for_the_caller_to_report():
    selected, skipped = P.select_panels(P.list_panels(layout_doc(["cell-table-1"])), "open")
    assert selected == [] and skipped[0]["panel"] == "cell-table-1"


def test_the_list_sentence_shows_open_closed_titles_and_what_cannot_be_exported():
    text = P.panels_sentence(P.list_panels(DOC))
    assert 'cell-plot-1' in text and '"UMAP by cell type"' in text
    assert "cell-table-1" in text and "(no image export)" in text and "closed" in text
    assert P.panels_sentence([]) == "This panel set has no panels."


@pytest.mark.parametrize("value,expected", [(None, ["png"]), ("svg", ["svg"]), ("PNG,svg", ["png", "svg"]),
                                            ("jpg", ["jpeg"]), (["webp", "png,webp"], ["webp", "png"]), ("", ["png"])])
def test_formats_default_to_png_and_accept_aliases(value, expected):
    assert P.parse_formats(value) == expected


def test_an_unknown_format_is_an_input_error_naming_the_choices():
    with pytest.raises(InputError, match="choose from png, svg, jpeg, webp"):
        P.parse_formats("pdf")


def test_size_overrides_are_validated_and_passed_to_the_page_only_when_set():
    assert P.ExportOptions().as_page() == {}
    got = P.ExportOptions(width=1200, scale=2, background="transparent").as_page()
    assert got == {"width": 1200, "scale": 2, "transparent": True}
    assert P.ExportOptions(background="opaque").as_page() == {"transparent": False}


@pytest.mark.parametrize("kwargs,match", [({"width": 5}, "--width"), ({"height": "9"}, "--height"),
                                          ({"scale": 0}, "--scale"), ({"scale": 20}, "--scale"),
                                          ({"background": "red"}, "--background"),
                                          ({"width": 5000, "scale": 2}, "10000 pixels"),
                                          ({"height": 9000}, "9000 pixels")])
def test_bad_size_overrides_are_refused_with_the_numbers(kwargs, match):
    with pytest.raises(InputError, match=match):
        P.ExportOptions(**kwargs)


@pytest.mark.parametrize("text,expected", [("UMAP by cell type", "UMAP-by-cell-type"), ("../../etc/passwd", "etc-passwd"),
                                           ("a/b\\c", "a-b-c"), (".hidden", "hidden"), ("CON", "_CON"), ("nul", "_nul"),
                                           ("naïve – plot", "na-ve-plot"), ("", ""), ("x" * 200, "x" * 60)])
def test_slugs_are_ascii_without_separators_dots_or_reserved_names(text, expected):
    assert P.slug(text) == expected


def panel(pid, title="", kind=None):
    return P.PanelInfo(pid, kind or P.panel_type(pid), title, True, True)


def test_directory_mode_names_files_by_id_and_title_slug(tmp_path):
    files = P.plan_outputs([panel("cell-plot-1", "UMAP by cell type"), panel("gene-plot-1")], ["png", "svg", "jpeg"], tmp_path)
    assert [p.name for _, _, p in files] == ["cell-plot-1_UMAP-by-cell-type.png", "cell-plot-1_UMAP-by-cell-type.svg",
                                              "cell-plot-1_UMAP-by-cell-type.jpg", "gene-plot-1.png", "gene-plot-1.svg",
                                              "gene-plot-1.jpg"]
    assert {p.parent for _, _, p in files} == {tmp_path}


def test_nothing_in_a_set_can_choose_the_directory(tmp_path):
    files = P.plan_outputs([panel("../../x-1", "../../evil"), panel("CON-2", "a/b")], ["png"], tmp_path)
    for _, _, path in files:
        assert path.parent == tmp_path and path.name.isascii() and "/" not in path.name and not path.name.startswith(".")


def test_two_panels_whose_names_slug_alike_never_share_a_file(tmp_path):
    files = P.plan_outputs([panel("cell-plot-1", "A b"), panel("cell-plot-1", "A-b")], ["png"], tmp_path)
    assert len({p for _, _, p in files}) == 2


def test_file_mode_takes_the_format_from_the_extension_and_adds_the_id_for_several_panels(tmp_path):
    one = P.plan_outputs([panel("cell-plot-1")], ["png"], tmp_path / "fig.svg")
    assert one[0][1:] == ("svg", tmp_path / "fig.svg")
    many = P.plan_outputs([panel("cell-plot-1"), panel("gene-plot-2")], ["png"], tmp_path / "fig.jpg")
    assert [(f, p.name) for _, f, p in many] == [("jpeg", "fig-cell-plot-1.jpg"), ("jpeg", "fig-gene-plot-2.jpg")]


def test_file_mode_with_a_conflicting_format_is_an_input_error(tmp_path):
    with pytest.raises(InputError, match="give a directory to write several formats"):
        P.plan_outputs([panel("cell-plot-1")], ["png", "svg"], tmp_path / "fig.png", formats_given=True)
    # without --format the extension decides, so nothing conflicts
    assert P.plan_outputs([panel("cell-plot-1")], ["png"], tmp_path / "fig.svg")[0][1] == "svg"


def test_an_existing_directory_with_an_image_extension_is_still_a_directory(tmp_path):
    (tmp_path / "pics.png").mkdir()
    files = P.plan_outputs([panel("cell-plot-1")], ["png"], tmp_path / "pics.png")
    assert files[0][2] == tmp_path / "pics.png" / "cell-plot-1.png"


def test_no_clobber_refuses_before_anything_is_drawn_and_lists_the_files(tmp_path):
    (tmp_path / "cell-plot-1.png").write_bytes(b"x")
    with pytest.raises(InputError) as raised:
        P.plan_outputs([panel("cell-plot-1"), panel("gene-plot-1")], ["png"], tmp_path, no_clobber=True)
    assert "cell-plot-1.png" in str(raised.value) and "gene-plot-1.png" not in str(raised.value)
    assert len(P.plan_outputs([panel("cell-plot-1")], ["png"], tmp_path)) == 1, "replacing is the default"


def test_the_default_output_is_the_current_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert P.plan_outputs([panel("cell-plot-1")], ["png"])[0][2].as_posix() == "cell-plot-1.png"


def test_a_plot_lists_the_panels_of_the_set_it_reads_and_a_table_lists_nothing():
    doc = layout_doc(["cell-table-1", "cell-plot-1", "cell-plot-2", "cell-gene-1"], closed=["cell-table-2", "gene-signature-S1"])
    configs = doc["view"]["layout"]["panelConfigs"]
    configs["cell-plot-1"].update(tableFilter="cell-table-1", title="Filtered")
    configs["cell-plot-2"].update(tableFilter="cell-table-2",
                                  color={"type": "cell-group", "key": "nothing-here", "history": {"x": {"key": "cell-table-1"}}})
    configs["cell-gene-1"].update(sections=[{"source": "gene-signature-S1", "rows": "genes"}], tableFilter="cell-gene-1")
    uses = {p.id: p.uses for p in P.list_panels(doc)}
    assert uses["cell-plot-1"] == ("cell-table-1",)
    assert uses["cell-plot-2"] == ("cell-table-2",), "a remembered earlier source (history) is no use"
    assert uses["cell-gene-1"] == ("gene-signature-S1",), "a panel does not use itself"
    assert uses["cell-table-1"] == () and uses["cell-table-2"] == ()
    assert [p.as_dict()["uses"] for p in P.list_panels(doc)][1] == ["cell-table-1"]
    assert "uses cell-table-1" in P.panels_sentence(P.list_panels(doc))


def test_uses_are_read_from_a_set_saved_before_v040_too():
    old = {"name": "Old", "panelConfigs": {
        "cell-table-1": {"id": "cell-table-1", "type": "cell-table", "config": {"id": "cell-table-1"}},
        "cell-plot-1": {"id": "cell-plot-1", "type": "cell-plot", "title": "P", "config": {"id": "cell-plot-1", "tableFilter": "cell-table-1"}}}}
    assert {p.id: p.uses for p in P.list_panels(old)} == {"cell-plot-1": ("cell-table-1",), "cell-table-1": ()}
