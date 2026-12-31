"""What ``agents.json`` holds, and what becomes of each part when a user is gone. conftest.py looks at every write of the server's tests: a part that
is not named here fails there, until somebody has said who takes it away."""
import json

import pytest

from annzarro.server.agent import forms, grants, limits, store
from annzarro.tests.server.admin_helpers import PASSWORD, USER
from annzarro.tests.server.agent_helpers import Page, make_agent_app, make_world
from annzarro.tests.server.agent_keys import Visitor, connected, world
from annzarro.tests.server.test_agent_account_end import _agent, _manager, _remove_by_admin, _table

WITH_THE_USER = "goes with the user"
PARTS = {**dict.fromkeys(forms.OF_A_USER, WITH_THE_USER),
         "invitations": "by user; accounts._drop_code, visitors._forget",
         "codes": "by user; accounts._drop_code; a visitor makes none",
         "code_accounts": "by user, beside the code; accounts._drop_code; a visitor makes none",
         "grants": "rows; accounts drops them, a visitor's that ended stay to tell their agents why, visitors.leave bounds them",
         "tokens": "of the grants, and goes with them",
         "visitors": "the visitors themselves",
         "visitors_left": "whose files are still to be removed; visitor_routes empties it",
         "version": "no user's", "salt": "no user's"}


def test_every_part_a_new_store_has_is_named_here():
    assert set(store.EMPTY) <= set(PARTS) and set(forms.OF_A_USER) <= set(store.EMPTY)


def _by_hand_and_made_anew(tmp_path, app, page):
    """Out of the users' table past AnnZarro, and an account of the same name after it, whose first page asks.
    Known: it looks where an agent, a code or an invitation is left; of a user who had none, a Pause all and a Later stay for the next account."""
    _table(app, lambda table: table.pop("bob"))
    _manager(app).create_user("bob", PASSWORD)
    assert Page(app, "bob").get("state").status_code == 200


@pytest.mark.parametrize("end", [_remove_by_admin, _by_hand_and_made_anew])
def test_an_account_that_ended_is_in_no_part_and_another_keeps_theirs(tmp_path, end):
    app = make_world(tmp_path, auth=True)
    page, other = Page(app, "bob"), Page(app, USER)
    _agent(app, page)
    for who in (page, other):
        for path, body in (("pause-all", {}), ("later", {"new": True})):
            assert who.post(path, body).status_code == 200
    assert page.post("pairing").status_code == 200
    gone, stays = grants.user_key("bob"), grants.user_key(USER)
    store.update(app.config, lambda data: data.setdefault("invitations", {}).update({gone: {"account": data["code_accounts"][gone], "live": []}}))
    data = store.read(app.config)
    assert all(gone in json.dumps(data[part]) for part in (*forms.OF_A_USER, "codes", "code_accounts", "invitations", "grants")), "there is something to take away"
    end(tmp_path, app, page)
    data = store.read(app.config)
    assert [part for part, rows in data.items() if gone in json.dumps(rows)] == []
    assert all(stays in data[part] for part in forms.OF_A_USER)


def test_a_visitor_who_left_is_in_no_part_but_the_rows_that_tell_why(tmp_path, monkeypatch):
    limits.reset()
    app, clock = world(tmp_path, monkeypatch, agent={"connections": True, "visitors": True})
    visitor = Visitor(app, "a")
    connected(app, visitor)
    for path, body in (("pause-all", {}), ("later", {"new": True})):
        assert visitor.post(path, body).status_code == 200
    data = store.read(app.config)
    assert all(visitor.key in data[part] for part in forms.OF_A_USER), "there is something to take away"
    clock.on(12 * 3600)
    Visitor(app, "b")
    assert [part for part, rows in store.read(app.config).items() if visitor.key in json.dumps(rows)] == ["grants"]


def test_a_part_nobody_has_named_is_not_written(tmp_path):
    with pytest.raises(AssertionError, match="who takes"):
        store.update(make_agent_app(tmp_path).config, lambda data: data.setdefault("newcomers", {"user:ann": 1}))
