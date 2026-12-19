"""A stored or written number that a float cannot hold must never stop the server (R1 review, M1).

A 401-digit integer for ``limits.name_search_timeout_s`` was accepted by the policy type, and then ``float()`` raised
in the name search's configuration on every request and at every start, since the overlay persists. The type now
refuses it, every limit has a ceiling, and the live-apply path falls back to the default for a value it cannot apply.
"""
import json
import os

import pytest

from annzarro.server import limits
from annzarro.server.policy import REGISTRY, Float, Int, PolicyValueError
from annzarro.server.policy.types import MAX_EXACT
from annzarro.tests.server.test_desktop_owner import BASE, HEADER, SETTINGS, TOKEN, build

HUGE = "1" + "0" * 400
H = {HEADER: TOKEN, **SETTINGS}

#: The ceiling of every limit with a maximum of its own (limits.py): pinned, so a change is a decision
CEILINGS = {
    "name_search_max_regex_chars": 100_000, "name_search_timeout_s": 3600, "max_sessions_per_user": 1_000_000, "max_sessions": 10_000_000,
    "max_sessions_mb": 10_000_000, "dataset_folder_max_entries": 1_000_000, "dataset_search_max_depth": 64,
    "dataset_search_max_entries": 100_000_000, "dataset_details_check_budget_s": 3600, "dataset_scan_max_entries": 1_000_000_000,
    "text_index_workers": 256, "text_index_store_timeout_s": 86_400, "text_index_max_stores": 10_000_000, "text_index_readme_kb": 1_048_576,
    "text_index_max_mb": 1_048_576, "text_index_ttl_s": 31_536_000, "read_user_share_percent": 100, "subset_wait_s": 86_400,
    "compute_budget_mb": 16_777_216, "group_code_cache_mb": 16_777_216, "max_requests": 1_000_000_000, "max_requests_jitter": 1_000_000_000,
    "limit_request_line": 1_073_741_824, "limit_request_fields": 32_768, "limit_request_field_size": 1_073_741_824, "max_request_mb": 1_048_576,
    "subset_budget_mb": 16_777_216, "max_read_mb": 16_777_216, "read_budget_mb": 16_777_216, "read_wait_s": 86_400,
}


@pytest.mark.parametrize("kind", [Int, Float])
@pytest.mark.parametrize("value", [10 ** 400, -10 ** 400, 2 ** 53 + 1, 2 ** 64])
def test_a_number_a_float_cannot_hold_is_refused(kind, value):
    with pytest.raises(PolicyValueError):
        kind(min=None).validate(value)
    assert kind(min=None).validate(MAX_EXACT) == MAX_EXACT


@pytest.mark.parametrize("name", sorted(CEILINGS))
def test_every_limit_has_its_ceiling(name):
    declared = REGISTRY.keys[f"limits.{name}"].type
    assert declared.max == CEILINGS[name], name
    assert declared.validate(CEILINGS[name]) == CEILINGS[name]
    with pytest.raises(PolicyValueError):
        declared.validate(CEILINGS[name] + 1)


def test_no_limit_is_left_unbounded():
    open_keys = [n for n, k in REGISTRY.keys.items() if n.startswith("limits.") and isinstance(k.type, (Int, Float)) and k.type.max is None]
    assert not open_keys, open_keys


def test_the_defaults_are_within_their_ceilings():
    for name, limit in limits.LIMITS.items():
        if limit.default is not None:
            assert limit.default <= CEILINGS[name], name


@pytest.fixture
def owner(tmp_path, monkeypatch):
    app = build(tmp_path, monkeypatch, electron=True, token=True)
    app.admin_dir = str(tmp_path / "state" / "annzarro_admin")
    return app


def test_a_put_of_a_huge_int_is_refused_and_the_server_goes_on(owner):
    client = owner.test_client()
    reply = client.put("/api/v1/admin/policy", headers=H, base_url=BASE, content_type="application/json",
                       data='{"limits.name_search_timeout_s": ' + HUGE + "}")
    assert reply.status_code == 400, reply.data[:200]
    assert not os.path.exists(os.path.join(owner.admin_dir, "overlay.json"))
    for url in ("/api/v1/admin/policy", "/desktop/settings", "/api/v1/datasets"):
        assert client.get(url, headers=H, base_url=BASE).status_code == 200, url


def test_an_overlay_already_holding_a_huge_int_still_lets_the_app_start(tmp_path, monkeypatch):
    state = tmp_path / "state" / "annzarro_admin"
    state.mkdir(parents=True)
    (state / "overlay.json").write_text(json.dumps({"version": 1, "policy": {
        "limits.name_search_timeout_s": 10 ** 400, "limits.max_sessions_mb": 10 ** 400, "limits.text_index_ttl_s": 5e300}}))
    app = build(tmp_path, monkeypatch, electron=True, token=True)
    client = app.test_client()
    for _ in range(2):                                  # every request resolves the limits again
        assert client.get("/api/v1/admin/policy", headers=H, base_url=BASE).status_code == 200
        assert client.get("/api/v1/datasets", headers=H, base_url=BASE).status_code == 200
    assert app.config["name_search_timeout_s"] == limits.LIMITS["name_search_timeout_s"].default
    assert app.config["max_sessions_mb"] == limits.LIMITS["max_sessions_mb"].default


def test_a_live_value_that_cannot_be_applied_falls_back_to_the_default(owner, monkeypatch):
    from annzarro.core import name_index
    real = name_index.configure
    seen = []

    def configure(*args):
        seen.append(args[3])
        if len(seen) == 1:
            raise OverflowError("int too large to convert to float")
        return real(*args)

    monkeypatch.setattr(name_index, "configure", configure)
    live = {"name_search_timeout_s": 5}
    limits._apply_live(owner, {}, live)         # the first call raises in the reader: the default is used and the request goes on
    assert owner.config["name_search_timeout_s"] == limits.LIMITS["name_search_timeout_s"].default
