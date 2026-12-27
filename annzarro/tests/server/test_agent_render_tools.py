"""The agent's side of the drawing lane: ``render``, ``get_render``, ``wait_for_render``, ``cancel_render`` and the figure resource read
(annzarro/server/agent/render_tools.py). The MCP transport that carries them is server-core's; these are the functions it calls."""
import pytest

from annzarro.server.agent import activity, grants, render_tools, renders, store
from annzarro.tests.server.agent_helpers import Page, kept, make_world
from annzarro.tests.server.test_agent_renders import CLAIM, Env, claimed, consented, document, finish, png


class FakeChecked:
    def __init__(self, doc, ok=True):
        self.document, self._ok = doc, ok
        self.redaction = None                  # a CheckResult has one (None: nothing to redact)
        self.shown = None                      # and the input-side redaction of one value (None: the request keeps the set's own ids and titles)
        self.stored = False                    # and whether the dataset stores the set (round 12: read with the grant's Values of the day)

    def as_dict(self):
        return {"ok": self._ok, "findings": [] if self._ok else [{"level": "error", "code": "x", "message": "bad"}]}


@pytest.fixture
def world(tmp_path, monkeypatch):
    app = make_world(tmp_path, auth=False)
    e = Env(app, Page(app))
    monkeypatch.setattr(renders, "clock", lambda: e.now)
    monkeypatch.setattr(grants, "clock", lambda: e.now)
    monkeypatch.setattr(render_tools, "resolve_set", lambda config, user, real, value: value)
    with app.app_context():
        yield e


def call(e, gid, **args):
    args = {"dataset": "a.zarr", "set": document(), "reason": "To look.", **args}
    return render_tools.render(e.app.config, e.user, None, e.grant(gid), args)


def test_a_set_with_errors_is_answered_with_its_findings_and_nothing_is_queued(world):
    gid = world.agent()
    out = call(world, gid, set=document("zzz-plot-a"))
    assert out["status"] == "invalid" and out["findings"] and all(f["level"] == "error" for f in out["findings"])
    assert renders.read(world.app.config)["requests"] == {}


#: subsets the page cannot read, and would open with other cells for
UNREADABLE = {"no col": {"n": None, "where": [{"type": "obs", "key": "A", "op": "in", "values": ["x"]}]}, "a text": "A == x", "a list": [{"col": "A", "op": "in", "values": ["x"]}],
              "no such op": {"where": [{"col": "A", "op": "is", "value": "x"}]}, "a condition in no list": {"where": {"col": "A", "op": "in", "values": ["x"]}},
              "a key too many": {"where": [{"col": "A", "op": "in", "values": ["x"], "negate": True}]}, "a key misspelled": {"wher": [{"col": "A", "op": "in", "values": ["x"]}]}}


@pytest.mark.parametrize("subset", UNREADABLE.values(), ids=UNREADABLE)
def test_a_subset_that_cannot_be_read_is_never_drawn_with_other_cells(world, subset):
    gid, wanted = world.agent(), document()
    wanted["view"]["subset"] = subset
    out = call(world, gid, set=wanted)
    assert out["status"] == "invalid" and {(f["level"], f["code"], f["path"].startswith("/view/subset")) for f in out["findings"]} == {("error", "bad_subset", True)}, out
    assert renders.read(world.app.config)["requests"] == {}


def test_a_drawing_says_that_a_filter_put_elsewhere_is_not_read(world):
    gid, wanted = world.agent(), document()
    wanted["view"]["filter"] = {"where": []}
    out = call(world, gid, set=wanted)
    assert out["status"] == "waiting_for_user" and [(f["code"], f["path"]) for f in out["findings"]] == [("key_ignored", "/view/filter")], out


def test_a_dataset_outside_the_grant_is_refused(world):
    gid = world.agent()
    with pytest.raises(render_tools.ToolRefusal) as refused:
        call(world, gid, dataset="b.zarr")
    assert refused.value.code == "dataset_not_in_grant" and refused.value.status == 403
    with pytest.raises(render_tools.ToolRefusal):
        call(world, gid, dataset="../../etc")
    assert renders.read(world.app.config)["requests"] == {}


def test_a_valid_set_is_queued_with_the_check_s_cleaned_document_and_recorded(world, monkeypatch):
    import annzarro.agent.check as check
    cleaned = document("cell-plot-a")
    monkeypatch.setattr(check, "check_panel_set", lambda real, doc, **kw: FakeChecked(cleaned))
    gid = world.agent()
    out = call(world, gid, set="whatever")
    assert out["status"] == "waiting_for_user" and out["total"] == 1 and out["agent"] == "Agent 1"
    assert renders.document_of(world.app.config, out["id"]) == cleaned, "the cleaned document is what is stored and drawn"
    rows = activity.of(world.app.config, world.user)[0]
    assert any(r.get("dataset") == kept(world.app, "a.zarr") and f'asked to draw 1 plots of {r["dataset_text"]}' in r["text"] for r in rows)


def test_limits_reach_the_agent_as_a_refusal_with_the_seconds_to_wait(world, monkeypatch):
    import annzarro.agent.check as check
    monkeypatch.setattr(check, "check_panel_set", lambda real, doc, **kw: FakeChecked(doc))
    gid = world.agent()
    call(world, gid)
    with pytest.raises(render_tools.ToolRefusal) as refused:
        call(world, gid)
    assert refused.value.status == 429 and refused.value.extra["retry_after"] > 0 and "has not begun" in refused.value.message


def test_an_agent_reads_only_its_own_drawings_and_gets_references_not_bytes(world):
    gid, other = world.agent(), world.agent()
    rid, token = claimed(world)    # a third agent's request, claimed
    mine = renders.create(world.app.config, world.user, world.grant(gid), dataset=kept(world.app, "a.zarr"), document=document(), purpose="figure", panels=None,
                          formats=None, width=800, height=600, scale=2, reason="r")
    with pytest.raises(render_tools.ToolRefusal) as refused:
        render_tools.get_render(world.app.config, world.user, world.grant(other), mine["id"])
    assert refused.value.status == 404
    with pytest.raises(render_tools.ToolRefusal):
        render_tools.cancel_render(world.app.config, world.user, world.grant(other), mine["id"])
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), mine["id"])
    assert got["status"] == "waiting_for_user" and "results" not in got


def test_a_finished_drawing_carries_its_code_linkage_and_a_reference_per_image(world):
    rid, token = claimed(world)
    finish(world, rid, token)
    gid = world.record(rid)["grant"]
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    first = got["results"][0]
    assert got["status"] == "done" and first["panel"] == "cell-plot-a" and first["state"] == "ready"
    assert first["panel_set"]["sha256"] == world.record(rid)["sha256"] and first["panel_set"]["document"]["name"] == "story"
    assert first["recipe"] == "none" and "export_panels" in first["python"] and first["cli"] == (
        "annzarro export a.zarr --panel-set story.json --panels cell-plot-a --format png --out figures"), first
    assert first["drawn_by"]["for"] == "Agent 1"
    assert first["images"] == [{"format": "png", "bytes": len(png()), "uri": f"annzarro-render://{rid}/cell-plot-a.png"}]
    assert "image_data" not in str(got) and "base64" not in str(got), "no image bytes in the answer"
    assert "_inline" not in got, "a figure is a reference; only a check travels inline"


def test_a_check_drawing_offers_its_images_inline_and_its_layout(world):
    gid = world.agent()
    made = renders.create(world.app.config, world.user, world.grant(gid), dataset=kept(world.app, "a.zarr"), document=document(), purpose="check", panels=None,
                          formats=None, width=None, height=None, scale=None, reason="r")
    world.page.post(f"renders/{made['id']}/consent")
    _, token = world.claim(made["id"])
    for p in ("cell-plot-a", "cell-plot-b", "layout"):
        assert world.put(made["id"], token, p, world.ok(png())).status_code == 200, p
    world.page.post(f"renders/{made['id']}/done", {}, headers={CLAIM: token})
    got = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert [i["panel"] for i in got["_inline"]] == ["layout", "cell-plot-a", "cell-plot-b"], "the picture of the whole set comes first"
    assert got["next"].startswith("Look at layout.png first") and list(got).index("layout") < list(got).index("results")
    assert got["layout"] == {"uri": f"annzarro-render://{made['id']}/layout.png"} and got["total"] == 2 and got["done"] == 2
    assert render_tools.inline_image(world.app.config, world.user, world.grant(gid), got["_inline"][0])["mimeType"] == "image/png"


def test_a_figure_is_read_through_its_reference_by_its_own_grant_only(world):
    rid, token = claimed(world)
    finish(world, rid, token)
    gid = world.record(rid)["grant"]
    other = world.agent()
    mime, data = render_tools.read_resource(world.app.config, world.user, world.grant(gid), f"annzarro-render://{rid}/cell-plot-a.png")
    assert mime == "image/png" and data == png()
    for who, uri in ((other, f"annzarro-render://{rid}/cell-plot-a.png"), (gid, f"annzarro-render://{rid}/cell-plot-a.jpg"),
                     (gid, f"annzarro-render://{rid}/../../agents.json"), (gid, f"annzarro-render://{rid}/cell-plot-a"), (gid, "file:///etc/passwd"),
                     (gid, "annzarro-render://zz/a.png"), (gid, 5)):
        with pytest.raises(render_tools.ToolRefusal) as refused:
            render_tools.read_resource(world.app.config, world.user, world.grant(who), uri)
        assert refused.value.status == 404, uri


def test_wait_for_render_returns_at_a_change_or_after_twenty_five_seconds(world):
    gid = world.agent()
    made = renders.create(world.app.config, world.user, world.grant(gid), dataset=kept(world.app, "a.zarr"), document=document(), purpose="figure", panels=None,
                          formats=None, width=None, height=None, scale=None, reason="r")
    clock = {"t": 0.0}
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        clock["t"] += seconds
    out = render_tools.wait_for_render(world.app.config, world.user, world.grant(gid), made["id"], clock=lambda: clock["t"], sleep=sleep)
    assert out["status"] == "waiting_for_user" and 24 <= sum(slept) <= 26, "nothing changed: it gave up at the limit"
    slept.clear()

    def sleep_then_consent(seconds):
        slept.append(seconds)
        world.page.post(f"renders/{made['id']}/consent")
    out = render_tools.wait_for_render(world.app.config, world.user, world.grant(gid), made["id"], clock=lambda: 0.0, sleep=sleep_then_consent)
    assert out["status"] != "waiting_for_user" and len(slept) == 1, "it came back at the change"
    world.end(made["id"])
    assert render_tools.wait_for_render(world.app.config, world.user, world.grant(gid), made["id"], sleep=lambda s: pytest.fail("a finished one does not wait"))["status"] == "cancelled"


def test_the_agent_can_cancel_its_own_drawing(world):
    rid, token = claimed(world)
    gid = world.record(rid)["grant"]
    assert render_tools.cancel_render(world.app.config, world.user, world.grant(gid), rid)["status"] == "cancelled"
    beat = world.page.post(f"renders/{rid}/heartbeat", {}, headers={CLAIM: token})
    assert beat.get_json()["stop"] is True


def test_a_drawing_says_when_the_filter_it_was_asked_for_did_not_apply(world):
    rid, token = claimed(world)
    asked = {"n": None, "seed": 0, "where": [{"col": "no_such_column", "op": "in", "values": ["x"]}]}
    sub = {"requested": asked, "applied": {"n": 300, "seed": 0}, "n": 300, "n_total": 300}
    world.put(rid, token, "cell-plot-a", world.ok(png(), subset=sub))
    world.put(rid, token, "cell-plot-b", world.ok(png(), subset={**sub, "applied": asked}))
    world.page.post(f"renders/{rid}/done", {}, headers={CLAIM: token})
    gid = world.record(rid)["grant"]
    first, second = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)["results"]
    assert first["subset"] == sub and [f["code"] for f in first["findings"]] == ["subset_not_applied"] and first["findings"][0]["level"] == "warning"
    assert second["subset"]["applied"] == asked and "findings" not in second, "applied as asked: no finding"
    assert render_tools.subset_not_applied(None) is False and render_tools.subset_not_applied({"requested": None}) is False


def test_the_filter_is_judged_applied_in_its_canonical_form_not_as_written(world):
    """Review M1: values out of order, numbers for text and swapped bounds are the same filter once the server has canonicalised them."""
    asked = {"n": None, "seed": 0, "where": [{"col": "cluster", "op": "in", "values": ["5", "3"]}]}
    applied = {"n": None, "seed": 0, "where": [{"col": "cluster", "op": "in", "values": ["3", "5"]}]}
    assert render_tools.subset_not_applied({"requested": asked, "applied": applied}) is False, "sorted values: applied as asked"
    numbers = {"n": None, "seed": 0, "where": [{"col": "cluster", "op": "in", "values": [5, 3]}]}
    assert render_tools.subset_not_applied({"requested": numbers, "applied": applied}) is False
    between = lambda lo, hi: {"n": None, "seed": 0, "where": [{"col": "x", "op": "between", "value": [lo, hi]}]}
    assert render_tools.subset_not_applied({"requested": between(9, 1), "applied": between(1, 9)}) is False
    assert render_tools.subset_not_applied({"requested": asked, "applied": {"n": 300, "seed": 0}}) is True, "the default was shown instead"
    assert render_tools.subset_not_applied({"requested": asked, "applied": None}) is True


def test_an_answer_that_did_not_wait_carries_the_pause_to_take_and_a_wait_reads_the_status_once(world):
    gid = world.agent()
    made = renders.create(world.app.config, world.user, world.grant(gid), dataset=kept(world.app, "a.zarr"), document=document(), purpose="figure", panels=None,
                          formats=None, width=None, height=None, scale=None, reason="r")
    given = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    out = render_tools.unwaited_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert out["next"] == "AnnZarro is busy, so this answer did not wait. Call get_render in 10 seconds."
    assert {k: v for k, v in out.items() if k != "next"} == given, "it is what get_render answers, plus the pause"
    assert out["next"] != render_tools.NEXT_AFTER_RENDER, "the text beside the one render returns is another"
    assert render_tools.unwaited_render(world.app.config, world.user, world.grant(gid), made["id"], first=given)["status"] == given["status"]
    reads = []
    real = render_tools.get_render
    render_tools.get_render = lambda *a, **k: (reads.append(1), real(*a, **k))[1]
    try:
        render_tools.wait_for_render(world.app.config, world.user, world.grant(gid), made["id"], first=given, clock=iter([0.0, 99.0]).__next__, sleep=lambda s: None)
    finally:
        render_tools.get_render = real
    assert reads == [], "the status the caller read is the first one: it is not read again"


def test_a_filter_of_sixty_values_is_judged_on_the_whole_body_not_on_the_record_cut_to_fifty(world):
    """Round 2 M2: the stored fact keeps 50 items of a list, so the verdict is made when it arrives, on all of it."""
    rid, token = claimed(world)
    values = [f"c{i:02d}" for i in range(60)]      # names that sort as written
    where = lambda vs: {"n": None, "seed": 0, "where": [{"col": "cluster", "op": "in", "values": vs}]}
    out_of_order = {"requested": where(list(reversed(values))), "applied": where(values), "n": 5, "n_total": 9}      # the same 60 values, sorted
    differs_late = {"requested": where(values), "applied": where(values[:55]), "n": 5, "n_total": 9}      # 5 values the dataset lacks, past the 50th
    world.put(rid, token, "cell-plot-a", world.ok(png(), subset=out_of_order))
    world.put(rid, token, "cell-plot-b", world.ok(png(), subset=differs_late))
    world.page.post(f"renders/{rid}/done", {}, headers={CLAIM: token})
    gid = world.record(rid)["grant"]
    first, second = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)["results"]
    assert len(first["subset"]["requested"]["where"][0]["values"]) == 50, "the record the agent reads is still cut"
    assert "findings" not in first, "the same filter in another order: no warning"
    assert [f["code"] for f in second["findings"]] == ["subset_not_applied"], "values lost past the 50th are still told"


def test_a_check_whose_set_had_no_layout_says_in_next_that_the_sizes_are_not_the_users(world):
    """3e item 5: plots drawn at the fallback size are told so in `next`, in AnnZarro's own words."""
    rid, token = claimed(world, purpose="check")
    world.put(rid, token, "cell-plot-a", world.ok(png()))
    world.put(rid, token, "cell-plot-b", world.ok(png()))
    world.put(rid, token, "layout", world.ok(png(), unplaced=2))
    world.page.post(f"renders/{rid}/done", {}, headers={CLAIM: token})
    gid = world.record(rid)["grant"]
    out = render_tools.get_render(world.app.config, world.user, world.grant(gid), rid)
    assert out["next"] == f"{render_tools.NEXT_LAYOUT_FIRST} {render_tools.NEXT_NO_LAYOUT}" and "720 by 450" in out["next"] and "not the sizes of the user's window" in out["next"]
    rid2, token2 = claimed(world, purpose="check")
    world.put(rid2, token2, "layout", world.ok(png(), unplaced="evil"))
    world.page.post(f"renders/{rid2}/done", {}, headers={CLAIM: token2})
    assert render_tools.get_render(world.app.config, world.user, world.grant(world.record(rid2)["grant"]), rid2)["next"] == render_tools.NEXT_LAYOUT_FIRST, "a tree was read: nothing more to say; a non-number is none"


def test_a_check_whose_legend_was_cut_says_so_in_next_beside_what_else_it_says(world):
    rid, token = claimed(world, purpose="check")
    world.put(rid, token, "layout", world.ok(png(), cut=1, scaled=True))
    world.page.post(f"renders/{rid}/done", {}, headers={CLAIM: token})
    out = render_tools.get_render(world.app.config, world.user, world.grant(world.record(rid)["grant"]), rid)
    assert render_tools.NEXT_CUT in out["next"] and render_tools.NEXT_SCALED in out["next"]


@pytest.mark.parametrize("purpose", ["figure", "check"])
def test_every_answer_of_a_drawing_names_the_open_panels_it_does_not_draw(world, purpose):
    gid = world.agent()
    made = call(world, gid, set=document("cell-plot-a", "cell-table-c"), purpose=purpose)
    app, grant = world.app.config, world.grant(gid)
    waited = render_tools.wait_for_render(app, world.user, grant, made["id"], clock=iter((0, 99)).__next__, sleep=lambda s: None)
    for out in (made, render_tools.get_render(app, world.user, grant, made["id"]), waited):
        assert out["not_drawn"]["panels"] == [{"id": "cell-table-c", "type": "cell-table"}] and out["total"] == 1, out
        assert ("layout.png" in out["not_drawn"]["why"]) == (purpose == "check")


def test_a_set_of_plots_alone_leaves_nothing_out(world):
    assert "not_drawn" not in call(world, world.agent())


def test_a_table_asked_for_by_its_id_is_told_from_an_id_the_set_does_not_have(world):
    gid = world.agent()
    for wanted, code in ((["cell-table-c"], "not_a_plot"), (["cell-plot-a", "cell-table-c"], "not_a_plot"), (["cell-table-z"], "unknown_panel")):
        with pytest.raises(render_tools.ToolRefusal) as refused:
            call(world, gid, set=document("cell-plot-a", "cell-table-c"), panels=wanted)
        assert refused.value.code == code, wanted


def test_without_values_a_stored_sets_left_out_panel_is_named_as_its_plots_are(world):
    gid = world.agent()
    shown = lambda value: value.replace("SECRET", "<cell name>") if isinstance(value, str) else value
    args = dict(dataset=kept(world.app, "a.zarr"), document=document("cell-plot-a", "cell-table-SECRET"), purpose="figure", formats=None, width=None, height=None,
                scale=None, reason="r", shown=shown, stored=True)
    codes = []
    for wanted in ("cell-table-SECRET", "cell-table-nobody", "cell-table-<cell name>"):
        with pytest.raises(renders.RenderError) as refused:
            renders.create(world.app.config, world.user, world.grant(gid), panels=[wanted], **args)
        codes.append(refused.value.code)
    assert codes == ["unknown_panel", "unknown_panel", "not_a_plot"], "a right guess of the name is told as a wrong one"
    long = "x" * 120
    for wanted, code in ((f"cell-table-<cell name>{long}", "not_a_plot"), (f"cell-table-SECRET{long}", "unknown_panel")):
        with pytest.raises(renders.RenderError) as refused:
            renders.create(world.app.config, world.user, world.grant(gid), panels=[wanted], **{**args, "document": document("cell-plot-a", f"cell-table-SECRET{long}")})
        assert refused.value.code == code, "the whole id as it is told, longer than an answer shows"
    made = renders.create(world.app.config, world.user, world.grant(gid), panels=None, **args)
    out = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert out["not_drawn"]["panels"] == [{"id": "cell-table-<cell name>", "type": "cell-table"}] and "SECRET" not in str(out)
    renders.update(world.app.config, lambda data: data["requests"][made["id"]].update(withheld=None))
    out = render_tools.get_render(world.app.config, world.user, world.grant(gid), made["id"])
    assert out["not_drawn"]["panels"] == [{"type": "cell-table"}], "a set with no form to tell: the type alone"


def test_a_queued_drawing_says_where_a_box_holds_few_values_and_which_key_has_no_effect(world):
    gid = world.agent()
    told = document("cell-gene-a")
    told["view"]["layout"]["panelConfigs"]["cell-gene-a"] = {"mode": "violin", "sections": []}
    out = call(world, gid, set=told)
    assert out["status"] == "waiting_for_user"
    assert [f["code"] for f in out["findings"]] == ["few_values"] and "group_cells" in out["findings"][0]["hint"]


def test_get_view_names_the_plots_the_user_added_from_this_agents_drawings_and_no_others(world):
    from annzarro.server.agent import tools
    from annzarro.tests.server.agent_helpers import upload
    mine, others = world.agent(), world.agent()
    for gid in (mine, others):
        assert world.page.post(f"grants/{gid}/scope", {"see_view": True}).status_code == 200
    rid, theirs = world.make(mine)["id"], world.make(others)["id"]
    view = {"v": 1, "layout": {"hierarchy": [{"type": "tile", "id": "cell-plot-new"}]}}

    def seen(gid, drawn):
        body = upload(view=view, **({"drawn": drawn} if drawn is not None else {}))
        assert world.page.put("view", body).status_code == 200
        return tools.get_view(tools.Context(world.app.config, world.grant(gid), False, None), {})
    drawn = {"cell-plot-new": rid, "cell-plot-b": theirs, "cell-plot-c": "f" * 16, "no panel": rid, "cell-plot-d": 7}
    assert seen(mine, drawn)["added"] == {"cell-plot-new": rid}
    assert seen(others, drawn)["added"] == {"cell-plot-b": theirs}
    assert "added" not in seen(mine, None) and "added" not in seen(mine, {"cell-plot-b": theirs})
