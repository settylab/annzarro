"""Every caller of the check hands it the site's lines, so a site that moves the subset or large-plot lines gets the same notes from the
tool, the proposal, the drawing and the command as from ``plot_spec``. Each test names the mutation it must catch: ``site=`` dropped from the call."""
import json
import logging

import pytest

from annzarro.agent import check as check_module
from annzarro.agent.plotspec.answer import plot_spec, site_lines
from annzarro.server.agent import limits, render_tools, tools
from annzarro.tests.agent.plotspec import cases as case_module
from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.server.agent_helpers import Page, make_world
from annzarro.tests.server.test_agent_mcp import allowed, call
from annzarro.tests.server.test_agent_proposals import World, doc
from annzarro.tests.server.test_agent_renders import Env, document

PLOT = doc("cell-plot-a")


@pytest.fixture(autouse=True)
def _fresh():
    limits.reset()
    tools._REFUSED.clear()
    yield
    limits.reset()


def codes(findings):
    return sorted({f.get("code") for f in findings if f.get("code") in ("large_plot_mode", "default_subset")})


def test_the_check_tool_gives_the_notes_of_the_sites_lines(tmp_path):
    """Mutation: `site=` dropped from tools.check_panel_set."""
    app = make_world(tmp_path, auth=False, agent={"connections": True, "values": True}, ui_large_plot_points=1)
    page, client = Page(app), app.test_client()
    token, _ = allowed(page)
    checked, bad = call(client, token, "check_panel_set", {"dataset": "a.zarr", "set": PLOT})
    spec, bad2 = call(client, token, "plot_spec", {"dataset": "a.zarr", "set": PLOT, "numbers": False})
    assert not bad and not bad2
    assert "large_plot_mode" in codes(checked["findings"]) and codes(checked["findings"]) == codes(spec["findings"])


def test_a_proposal_is_checked_with_the_sites_lines(tmp_path):
    """Mutation: `site=` dropped from proposal_tools.propose_view."""
    world = World(tmp_path, ui_large_plot_points=1)
    made = world.ok(set=PLOT)
    assert "large_plot_mode" in codes(made["findings"])


def test_a_drawing_is_checked_with_the_sites_lines(tmp_path, monkeypatch):
    """Mutation: `site=` dropped from render_tools.render."""
    app = make_world(tmp_path, auth=False, ui_large_plot_points=123, ui_subset_threshold=45)
    env = Env(app, Page(app))
    seen = []

    class Checked:
        document = document("cell-plot-a")

        def as_dict(self):
            return {"ok": False, "findings": []}
    monkeypatch.setattr(render_tools, "resolve_set", lambda config, user, real, value: value)
    monkeypatch.setattr(check_module, "check_panel_set", lambda real, doc_, **kw: seen.append(kw.get("site")) or Checked())
    gid = env.agent()
    with app.app_context():
        render_tools.render(app.config, env.user, None, env.grant(gid), {"dataset": "a.zarr", "set": document(), "reason": "To look."})
    assert seen == [site_lines(app.config)] and (seen[0]["large_plot_points"], seen[0]["subset_threshold"]) == (123, 45)


def test_the_check_command_reads_the_site_lines_of_its_configuration(tmp_path, capsys):
    """Mutation: `site=` dropped from panel_sets_command._check_command."""
    from annzarro.cli import main
    previous = logging.root.manager.disable
    path = store_module.make_store(tmp_path / "plot.zarr")
    config = tmp_path / "site.yaml"
    config.write_text("ui:\n  defaults:\n    subset_threshold: 100\n    subset_size: 50\n    large_plot_points: 1\n", encoding="utf-8")
    document_ = json.loads(json.dumps(case_module.CASES[[c["name"] for c in case_module.CASES].index("embedding_gene")]["document"]))
    document_["view"].pop("subset", None)
    file = tmp_path / "set.json"
    file.write_text(json.dumps(document_), encoding="utf-8")
    try:
        main(["--config", str(config), "panel-sets", "check", path, str(file), "--json"])
        checked = json.loads(capsys.readouterr().out)
        spec = plot_spec(path, document_, numbers=False, site=site_lines({"ui_subset_threshold": 100, "ui_subset_size": 50, "ui_large_plot_points": 1}))
    except SystemExit:
        pytest.fail("the command exited")
    finally:
        logging.disable(previous)
    assert codes(checked["findings"]) == codes(spec["findings"]) and "large_plot_mode" in codes(checked["findings"])
