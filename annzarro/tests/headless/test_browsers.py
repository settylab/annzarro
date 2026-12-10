"""Finding a browser against a fake file system: nothing is started."""
import os

import pytest

from annzarro.headless import browsers as b


class Fs:
    """A set of 'programs' (paths) and a PATH table."""

    def __init__(self, *programs, on_path=None):
        self.programs = set(programs)
        self.on_path = on_path or {}

    def exists(self, path):
        return path in self.programs

    def which(self, name):
        return self.on_path.get(name)


def find(fs, explicit=None, platform="linux", env=None, registry=lambda exe: None):
    return b.find_browser(explicit, platform=platform, env=env or {}, exists=fs.exists, which=fs.which,
                          registry=registry)


def test_an_explicit_path_wins_over_everything():
    fs = Fs("/x/mine", "/usr/bin/google-chrome", on_path={"google-chrome": "/usr/bin/google-chrome"})
    got = find(fs, "/x/mine", env={"ANNZARRO_BROWSER": "/usr/bin/google-chrome"})
    assert (got.path, got.source) == ("/x/mine", "--browser")


def test_the_environment_variable_comes_next():
    fs = Fs("/y/env", "/usr/bin/chromium", on_path={"chromium": "/usr/bin/chromium"})
    got = find(fs, env={"ANNZARRO_BROWSER": "/y/env"})
    assert (got.path, got.source) == ("/y/env", "ANNZARRO_BROWSER")


@pytest.mark.parametrize("explicit,env", [("/nowhere", {}), (None, {"ANNZARRO_BROWSER": "/nowhere"})])
def test_a_path_that_is_not_a_program_is_an_error_not_a_fall_through(explicit, env):
    fs = Fs("/usr/bin/chromium", on_path={"chromium": "/usr/bin/chromium"})
    with pytest.raises(b.BrowserError, match="/nowhere"):
        find(fs, explicit, env=env)


def test_linux_prefers_chrome_then_chromium_then_edge_by_name_order():
    fs = Fs("/u/chromium", "/u/edge", on_path={"chromium": "/u/chromium", "microsoft-edge": "/u/edge"})
    assert find(fs).path == "/u/chromium"
    assert find(Fs("/u/edge", on_path={"microsoft-edge": "/u/edge"})).name == "Microsoft Edge"


def test_the_same_program_under_two_names_is_listed_once():
    fs = Fs("/u/c", on_path={"google-chrome": "/u/c", "google-chrome-stable": "/u/c"})
    assert len(b.installed_candidates("linux", {}, fs.exists, fs.which)) == 1


def test_mac_looks_in_applications_then_the_users_applications():
    chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    mine = "/Users/me/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"
    got = find(Fs(mine, chrome), platform="darwin", env={"HOME": "/Users/me"})
    assert got.path == chrome and got.name == "Google Chrome"
    assert find(Fs(mine), platform="darwin", env={"HOME": "/Users/me"}).path == mine


def test_windows_uses_the_registry_then_program_files():
    reg = {"chrome.exe": r"C:\Reg\chrome.exe"}
    fs = Fs(r"C:\Reg\chrome.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")
    got = find(fs, platform="win32", env={"PROGRAMFILES": r"C:\Program Files"}, registry=reg.get)
    assert got.path == r"C:\Reg\chrome.exe"
    edge_only = Fs(os.path.join(r"C:\Program Files", r"Microsoft\Edge\Application\msedge.exe"))
    got = find(edge_only, platform="win32", env={"PROGRAMFILES": r"C:\Program Files"})
    assert got.name == "Microsoft Edge"


def test_nothing_found_is_none_and_nothing_is_started():
    assert find(Fs()) is None


def make_playwright(tmp_path, platform_dirs):
    for rel in platform_dirs:
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n")
        path.chmod(0o755)
    for revision in {rel.split("/")[0] for rel in platform_dirs}:
        (tmp_path / revision / "INSTALLATION_COMPLETE").write_text("")


def test_playwrights_cache_is_the_last_resort_and_the_newest_headless_shell_comes_first(tmp_path):
    make_playwright(tmp_path, [
        "chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell",
        "chromium_headless_shell-1248/chrome-headless-shell-linux64/chrome-headless-shell",
        "chromium-1248/chrome-linux/chrome",
    ])
    env = {"PLAYWRIGHT_BROWSERS_PATH": str(tmp_path)}
    got = b.find_browser(None, platform="linux", env=env, which=lambda n: None)
    assert got.source == "playwright" and "chromium_headless_shell-1248" in got.path
    paths = [c.path for c in b.playwright_candidates("linux", env)]
    assert [p.split(os.sep)[-3] for p in paths] == [
        "chromium_headless_shell-1248", "chromium_headless_shell-1243", "chromium-1248"]


def test_an_installed_browser_beats_playwrights_copy(tmp_path):
    make_playwright(tmp_path, ["chromium-1248/chrome-linux/chrome"])
    fs = Fs("/u/chromium", on_path={"chromium": "/u/chromium"})
    got = b.find_browser(None, platform="linux", env={"PLAYWRIGHT_BROWSERS_PATH": str(tmp_path)},
                         exists=lambda p: p == "/u/chromium" or os.path.isfile(p), which=fs.which)
    assert got.source == "installed"


def test_an_unfinished_playwright_download_is_ignored(tmp_path):
    make_playwright(tmp_path, ["chromium-1248/chrome-linux/chrome"])
    (tmp_path / "chromium-1248" / "INSTALLATION_COMPLETE").unlink()
    assert b.playwright_candidates("linux", {"PLAYWRIGHT_BROWSERS_PATH": str(tmp_path)}) == []


def test_playwrights_cache_directory_per_platform():
    assert b._playwright_cache_dirs("darwin", {"HOME": "/h"}) == ["/h/Library/Caches/ms-playwright"]
    assert b._playwright_cache_dirs("linux", {"HOME": "/h"}) == [os.path.join("/h", ".cache", "ms-playwright")]
    assert b._playwright_cache_dirs("linux", {"HOME": "/h", "XDG_CACHE_HOME": "/c"}) == ["/c/ms-playwright"]
    assert b._playwright_cache_dirs("win32", {"LOCALAPPDATA": "L"}) == [os.path.join("L", "ms-playwright")]
    assert b._playwright_cache_dirs("linux", {"PLAYWRIGHT_BROWSERS_PATH": "/p"}) == ["/p"]


def test_the_no_browser_message_names_the_three_ways_out():
    text = b.no_browser_message()
    assert "--browser PATH" in text and "ANNZARRO_BROWSER" in text
    assert "pip install 'annzarro[export]' && python -m playwright install chromium" in text


@pytest.mark.parametrize("product,major", [
    ("Chrome/131.0.6778.86", 131), ("HeadlessChrome/120.0.6099.0", 120), ("Google Chrome 99.0.4844.51", 99),
    ("Edg/121.0.2277.83", 121), ("something odd", None), (None, None)])
def test_the_major_version_is_read_from_a_product_string(product, major):
    assert b.major_version(product) == major


def test_a_browser_older_than_120_is_refused_with_the_version_found():
    with pytest.raises(b.BrowserError, match="Chrome/99.0.4844.51 is too old"):
        b.check_version("Chrome/99.0.4844.51")
    b.check_version("Chrome/120.0.0.0")
    b.check_version("unreadable")
