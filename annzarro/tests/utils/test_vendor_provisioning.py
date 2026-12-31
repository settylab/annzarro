"""Vendor-provisioning guards for BUG #1 (missing ``static/vendor/`` -> UI 404s).

These are pure static checks -- no server, no assets, no network -- so they run
everywhere and pin the two halves of the fix:

  1. *Manifest completeness*: every ``vendor/...`` file ``index.html`` references
     must have an entry in ``scripts/vendor-assets.json`` (the pinned manifest
     both ``annzarro-install.py`` and the wheel build install from). If the
     template grows a new bundle but the manifest is never taught about it, the
     asset 404s in every deploy and is missing from every wheel -- exactly the
     silent gap behind bug #1. (Catches drift the runtime smoke test only
     catches once a deploy is already broken.)

  2. *Supervisor self-provisioning*: ``run-supervised.sh`` must self-provision
     vendor assets on a fresh clone (the gitignored tree is empty there), guarded
     by a sentinel, so a pilot deploy can't silently come up bundle-less.
"""
import hashlib
import http.client
import importlib.util
import io
import json
import os
import re
import runpy
import ssl
import subprocess
import sys
import threading
import time
import types
import urllib.error
import urllib.parse

import pytest

_THIS = os.path.abspath(__file__)
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(_THIS))))
INDEX_HTML = os.path.join(REPO_ROOT, "templates", "index.html")
MANIFEST = os.path.join(REPO_ROOT, "scripts", "vendor-assets.json")
LICENSES_DIR = os.path.join(REPO_ROOT, "annzarro", "THIRD_PARTY_LICENSES")
SUPERVISOR = os.path.join(REPO_ROOT, "run-supervised.sh")
VENDOR_DIR = os.path.join(REPO_ROOT, "static", "vendor")
# main.js sets up a bootstrap.Modal at boot; this bundle missing == "bootstrap is
# not defined" == "Initialization failed". It is the canonical sentinel.
VENDOR_SENTINEL = os.path.join(VENDOR_DIR, "js", "bootstrap.bundle.min.js")


def _referenced_vendor_files():
    html = open(INDEX_HTML).read()
    refs = set(re.findall(r"(?:filename=|static_url\()'vendor/([^']+)'", html))
    return refs


def _manifest():
    with open(MANIFEST) as f:
        return json.load(f)


def _manifest_paths():
    return {entry["path"] for comp in _manifest()["components"] for entry in comp["files"]}


def _vendor_tool():
    spec = importlib.util.spec_from_file_location(
        "_vendor_assets_under_test", os.path.join(REPO_ROOT, "scripts", "vendor_assets.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_referenced_vendor_file_is_in_install_manifest():
    """index.html must reference nothing the manifest doesn't provide (BUG #1)."""
    referenced = _referenced_vendor_files()
    assert referenced, "parsed no vendor references from index.html"
    missing = sorted(referenced - _manifest_paths())
    assert not missing, (
        "index.html references vendor assets that scripts/vendor-assets.json does "
        f"not pin -> they will 404 in every deploy and every wheel: {missing}"
    )


def test_manifest_ships_nothing_the_ui_does_not_load():
    """The reverse direction: every pinned file is referenced by index.html,
    or is a web font that a referenced stylesheet loads. Unused bundles cost
    every install megabytes (pdfmake + vfs_fonts alone were 2.1 MB) and add
    licenses to track for nothing."""
    referenced = _referenced_vendor_files()
    fonts = {p for p in _manifest_paths() if p.startswith("webfonts/")}
    css_text = ""
    for rel in referenced:
        if rel.endswith(".css"):
            css_text += open(os.path.join(REPO_ROOT, "static", "vendor", rel)).read() \
                if os.path.isfile(os.path.join(REPO_ROOT, "static", "vendor", rel)) else ""
    unused = sorted(_manifest_paths() - referenced - fonts)
    assert not unused, f"pinned but never loaded by index.html: {unused}"
    if css_text:  # provisioned: the fonts must actually be loaded by some CSS
        orphans = sorted(f for f in fonts if os.path.basename(f) not in css_text)
        assert not orphans, f"pinned web fonts no stylesheet loads: {orphans}"


def test_manifest_entries_are_pinned_and_licensed():
    """Every vendored file has a URL (or a repository file), a SHA-256 and an SPDX license, and every
    license text the manifest cites ships in THIRD_PARTY_LICENSES."""
    for comp in _manifest()["components"]:
        assert comp["license"] and comp["version"], comp["name"]
        for text in comp["license_files"]:
            assert os.path.isfile(os.path.join(LICENSES_DIR, text)), (comp["name"], text)
        for entry in comp["files"]:
            assert re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]), entry["path"]
            if "local" in entry:  # built in this repository, not fetched
                assert os.path.isfile(os.path.join(REPO_ROOT, entry["local"])), entry["path"]
            else:
                assert entry["url"].startswith("https://"), entry["path"]
                hosts = [urllib.parse.urlsplit(entry[name]).hostname for name in ("url", "also") if name in entry]
                assert entry.get("also", "https://").startswith("https://") and len(set(hosts)) == len(hosts), "a second server is another one"
                assert "also" in entry or hosts == ["cdn.datatables.net"], f"{entry['path']}: one server alone holds these bytes?"


def test_third_party_notice_is_generated_from_the_manifest():
    """THIRD_PARTY_LICENSES/README.md must not drift from the manifest."""
    with open(os.path.join(LICENSES_DIR, "README.md")) as f:
        committed = f.read()
    assert committed == _vendor_tool().render_notice(), (
        "run `python scripts/vendor_assets.py --notice` and commit the result"
    )


def test_provisioned_vendor_files_match_their_checksums():
    """A provisioned static/vendor/ must hold exactly the pinned bytes."""
    if not os.path.isdir(VENDOR_DIR):
        pytest.skip("static/vendor/ not provisioned in this environment")
    missing, mismatched = _vendor_tool().verify(VENDOR_DIR)
    assert not mismatched, f"vendored files differ from the pinned SHA-256: {mismatched}"
    assert not missing, f"vendored files missing (run scripts/vendor_assets.py): {missing}"


def _no_certificates(*args, **kwargs):
    raise ssl.SSLCertVerificationError("certificate verify failed: unable to get local issuer certificate")


def test_a_download_that_fails_ends_the_command_with_an_error(tmp_path, monkeypatch, capsys):
    """CI and the app's build run the command as a step: only its exit status stops them."""
    tool = _vendor_tool()
    monkeypatch.setattr(tool.urllib.request, "urlopen", _no_certificates)
    assert tool.main(["--dest", str(tmp_path)]) == 1
    assert "certificate verify failed" in capsys.readouterr().err


class _Cdn:
    """Stands in for the servers of the manifest: gives `answers` one after the other, and counts the pauses between."""

    def __init__(self, tool, monkeypatch, answers):
        self.answers, self.asked, self.pauses = list(answers), [], []
        monkeypatch.setattr(tool.urllib.request, "urlopen", self.open)
        sleep, me = time.sleep, threading.get_ident()         # the whole process's sleep: another test's server may still write its snapshots every 2 s
        monkeypatch.setattr(time, "sleep", lambda s: self.pauses.append(s) if threading.get_ident() == me else sleep(s))

    def open(self, request, timeout=None):
        self.asked.append(request.full_url)
        answer = self.answers.pop(0)
        if isinstance(answer, int):
            raise urllib.error.HTTPError(request.full_url, answer, "refused", {}, None)
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer)


FIRST, SECOND = "https://example.org/one.js", "https://example.net/one.js"


def _one_file(tool, monkeypatch, data=b"the pinned bytes", **more):
    """A manifest of one file."""
    entry = {"path": "js/one.js", "url": FIRST, "sha256": hashlib.sha256(data).hexdigest(), **more}
    monkeypatch.setattr(tool, "load_manifest", lambda: {"components": [{"name": "One", "version": "1", "license": "MIT", "files": [entry]}]})
    return data


@pytest.mark.parametrize("refusal", [403, 429, 503, ConnectionResetError("reset"), urllib.error.URLError(TimeoutError("timed out")), http.client.IncompleteRead(b"half")],
                         ids=str)
def test_a_refused_file_is_asked_for_again_after_a_growing_pause(tmp_path, monkeypatch, refusal):
    tool = _vendor_tool()
    data = _one_file(tool, monkeypatch)
    cdn = _Cdn(tool, monkeypatch, [refusal, refusal, data])
    assert tool.main(["--dest", str(tmp_path)]) == 0
    assert (tmp_path / "js" / "one.js").read_bytes() == data
    assert len(cdn.asked) == 3 and len(cdn.pauses) == 2 and 0 < cdn.pauses[0] < cdn.pauses[1]


def test_it_is_not_asked_for_without_end_and_a_missing_file_only_once(tmp_path, monkeypatch, capsys):
    tool = _vendor_tool()
    _one_file(tool, monkeypatch)
    cdn = _Cdn(tool, monkeypatch, [403] * 9)
    assert tool.main(["--dest", str(tmp_path)]) == 1
    assert 2 < len(cdn.asked) < 9 and len(cdn.pauses) == len(cdn.asked) - 1 and "403" in capsys.readouterr().err
    cdn = _Cdn(tool, monkeypatch, [404] * 9)
    assert tool.main(["--dest", str(tmp_path)]) == 1
    assert len(cdn.asked) == 1 and cdn.pauses == []


@pytest.mark.parametrize("refusal", [403, 404, ConnectionResetError("reset")], ids=str)
def test_a_file_the_first_server_does_not_give_comes_from_the_second_at_once(tmp_path, monkeypatch, refusal):
    tool = _vendor_tool()
    data = _one_file(tool, monkeypatch, also=SECOND)
    cdn = _Cdn(tool, monkeypatch, [refusal, data])
    assert tool.main(["--dest", str(tmp_path)]) == 0
    assert (tmp_path / "js" / "one.js").read_bytes() == data
    assert cdn.asked == [FIRST, SECOND] and cdn.pauses == [], "no pause before the second"


def test_the_second_server_is_trusted_no_more_than_the_first(tmp_path, monkeypatch, capsys):
    tool = _vendor_tool()
    data = _one_file(tool, monkeypatch, also=SECOND)
    for answers, asked in (([403, b"other bytes", data], [FIRST, SECOND]), ([b"other bytes", data], [FIRST])):
        cdn = _Cdn(tool, monkeypatch, answers)
        assert tool.main(["--dest", str(tmp_path)]) == 1
        assert f"checksum mismatch for {asked[-1]}:" in capsys.readouterr().err and cdn.asked == asked and cdn.pauses == []
        assert not (tmp_path / "js" / "one.js").exists()


def test_a_file_neither_server_gives_is_an_error_that_names_both(tmp_path, monkeypatch, capsys):
    tool = _vendor_tool()
    data = _one_file(tool, monkeypatch, also=SECOND)
    cdn = _Cdn(tool, monkeypatch, [403, 503] * 9)
    assert tool.main(["--dest", str(tmp_path)]) == 1
    said = capsys.readouterr().err
    assert "cannot download" in said and f"{FIRST}: HTTP Error 403" in said and f"{SECOND}: HTTP Error 503" in said
    assert cdn.asked == [FIRST, SECOND] * (len(cdn.pauses) + 1) and len(cdn.pauses) == len(tool.PAUSES)
    cdn = _Cdn(tool, monkeypatch, [404, 404])
    assert tool.main(["--dest", str(tmp_path)]) == 1 and cdn.pauses == [], "gone from both: not asked for again"
    cdn = _Cdn(tool, monkeypatch, [404, 503, 404, data])
    assert tool.main(["--dest", str(tmp_path)]) == 0 and len(cdn.pauses) == 1, "one of them may still give it"


def test_other_bytes_than_the_pinned_ones_are_refused_at_once_whether_sent_or_kept(tmp_path, monkeypatch, capsys):
    tool = _vendor_tool()
    data = _one_file(tool, monkeypatch)
    cdn = _Cdn(tool, monkeypatch, [b"other bytes", data])
    assert tool.main(["--dest", str(tmp_path)]) == 1
    assert "checksum mismatch" in capsys.readouterr().err and len(cdn.asked) == 1 and not (tmp_path / "js" / "one.js").exists()
    (tmp_path / "js").mkdir(exist_ok=True)
    (tmp_path / "js" / "one.js").write_bytes(b"kept, and changed since")
    assert tool.main(["--dest", str(tmp_path)]) == 1
    assert "do not match" in capsys.readouterr().err and len(cdn.asked) == 1
    (tmp_path / "js" / "one.js").write_bytes(data)
    assert tool.main(["--dest", str(tmp_path)]) == 0 and len(cdn.asked) == 1, "a kept file that is right is not fetched"


def _steps(*path):
    yaml = pytest.importorskip("yaml")
    with open(os.path.join(REPO_ROOT, ".github", *path), encoding="utf-8") as f:
        loaded = yaml.safe_load(f)
    return loaded["runs"]["steps"] if "runs" in loaded else [step for job in loaded["jobs"].values() for step in job["steps"]]


def test_the_kept_files_go_by_the_pins_and_are_checked_before_they_are_used_and_before_they_are_kept():
    kept = lambda steps: [i for i, step in enumerate(steps) if (step.get("with") or {}).get("path") == "static/vendor"]      # noqa: E731
    seen = []
    for steps in (_steps("actions", "setup-annzarro", "action.yml"), _steps("workflows", "container.yml")):
        checks = [i for i, step in enumerate(steps) if "scripts/vendor_assets.py" in step.get("run", "")]
        assert len(kept(steps)) == 2 and len(checks) == 1, "fetched from an earlier run, and kept for the next"
        (restore, save), [check] = kept(steps), checks
        assert restore < check and save == check + 1, "what is kept is what was checked"
        assert check - restore <= 2, "nothing uses them unchecked"
        for i, what in ((restore, "restore"), (save, "save")):
            assert re.fullmatch(rf"actions/cache/{what}@[0-9a-f]{{40}}", steps[i]["uses"]), "pinned by its hash"
        name = steps[restore]["id"]
        assert steps[save]["with"]["key"] == f"${{{{ steps.{name}.outputs.cache-primary-key }}}}"
        assert steps[save]["if"] == f"steps.{name}.outputs.cache-hit != 'true'"
        seen.append(steps[restore]["with"])
    assert seen[0] == seen[1], "one cache for both"
    assert set(seen[0]) == {"path", "key"}, "no other key to fall back to"
    assert all(name in seen[0]["key"] for name in ("hashFiles(", "scripts/vendor-assets.json", "scripts/vendor_assets.py"))
    installs = _steps("workflows", "tests.yml")
    [restore] = kept(installs)
    assert re.fullmatch(r"actions/cache/restore@[0-9a-f]{40}", installs[restore]["uses"]), "read there, and never written"
    assert installs[restore]["with"] == seen[0] and installs[restore + 1]["run"] == "pip install .", "setup.py checks them"
    assert installs[restore]["if"] == "matrix.python != '3.14'", "one install fetches them, as a user's own does"
    for ships in ("build.yml", "release.yml"):
        assert kept(_steps("workflows", ships)) == [], "what ships is fetched anew"


def test_a_wheel_without_the_pages_files_is_not_built(monkeypatch):
    """The desktop app's build installs a wheel of the checkout, and a command of it that fails ends the build."""
    # setuptools is not installed beside the tests: what setup.py takes from it, and no more
    parts = {name: types.ModuleType(name) for name in ("setuptools", "setuptools.command", "setuptools.command.build_py", "setuptools.command.sdist")}
    parts["setuptools"].find_packages, parts["setuptools"].setup = lambda **kwargs: [], lambda **kwargs: None
    built = []
    parts["setuptools.command.build_py"].build_py = parts["setuptools.command.sdist"].sdist = type("Command", (), {"run": lambda self: built.append(self)})
    for name, module in parts.items():
        monkeypatch.setitem(sys.modules, name, module)
    setup = runpy.run_path(os.path.join(REPO_ROOT, "setup.py"))

    def fails(*args, **kwargs):
        raise setup["vendor"].VendorError("cannot download")
    monkeypatch.setattr(setup["vendor"], "ensure", fails)
    for command in ("build_py", "sdist"):
        with pytest.raises(SystemExit, match="cannot download"):
            setup[command]().run()
    assert not built
    spec = importlib.util.spec_from_file_location("_build_server", os.path.join(REPO_ROOT, "annzarro", "desktop", "scripts", "build_server.py"))
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    with pytest.raises(subprocess.CalledProcessError):
        build.run([sys.executable, "-c", "raise SystemExit(1)"])


def test_supervisor_self_provisions_vendor():
    """run-supervised.sh must fetch vendor assets if absent (operational BUG #1 fix)."""
    if not os.path.isfile(SUPERVISOR):
        pytest.skip("run-supervised.sh not present in this checkout")
    sh = open(SUPERVISOR).read()
    assert "download_external_resources" in sh, (
        "run-supervised.sh does not drive annzarro-install.py's vendor download "
        "-- a fresh pilot clone would come up with an unprovisioned static/vendor/"
    )
    assert "VENDOR_SENTINEL" in sh or "bootstrap.bundle.min.js" in sh, (
        "run-supervised.sh has no vendor sentinel guard"
    )


def test_vendor_sentinel_present_when_dir_exists():
    """A populated static/vendor/ must include the critical bootstrap bundle.

    Skips when vendor isn't provisioned at all (e.g. a CI job that hasn't run the
    fetch step) so this doesn't false-fail; it exists to catch a *partial* vendor
    tree -- the failure mode where some bundles are present and the load-bearing
    one is not.
    """
    if not os.path.isdir(VENDOR_DIR):
        pytest.skip("static/vendor/ not provisioned in this environment")
    assert os.path.isfile(VENDOR_SENTINEL), (
        f"static/vendor/ exists but the critical bundle is missing: {VENDOR_SENTINEL}"
    )


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
