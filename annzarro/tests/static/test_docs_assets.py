"""The docs screenshots and figures live in settylab/annzarro-docs-assets, pinned by docs/assets.lock (scripts/docs_assets.py).

The lock must name a full commit, the screenshot folders must stay out of this repository, and the fetch script must be
idempotent and fail loudly: tried against a local repository made here, never the network.
"""
import importlib.util
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[3]


def _load():
    spec = importlib.util.spec_from_file_location("docs_assets", ROOT / "scripts" / "docs_assets.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args], cwd=cwd, check=True,
                   capture_output=True)


def test_the_lock_pins_a_full_commit_of_the_assets_repository():
    repo, sha = _load().read_lock()
    assert repo.endswith("settylab/annzarro-docs-assets.git")
    assert len(sha) == 40


def test_no_screenshot_or_figure_is_tracked_in_this_repository():
    tracked = subprocess.run(["git", "ls-files", "docs/_static/screens", "docs/_static/figures"], cwd=ROOT,
                             capture_output=True, text=True, encoding="utf-8", check=True).stdout.split()
    assert tracked == [], "they live in settylab/annzarro-docs-assets: commit them there and bump docs/assets.lock"


def test_read_the_docs_fetches_them_before_the_build():
    config = (ROOT / ".readthedocs.yaml").read_text()
    assert "scripts/docs_assets.py" in config


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A fake assets repository with one commit, and a docs tree the script writes into."""
    assets = tmp_path / "assets"
    (assets / "docs" / "_static" / "screens" / "user-guide").mkdir(parents=True)
    (assets / "docs" / "_static" / "figures").mkdir(parents=True)
    (assets / "docs" / "_static" / "screens" / "user-guide" / "a.png").write_bytes(b"png-a")
    (assets / "docs" / "_static" / "figures" / "f.svg").write_text("<svg/>")
    _git(assets, "init", "-q")
    _git(assets, "add", "-A")
    _git(assets, "commit", "-q", "-m", "assets")
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=assets, capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()
    work = tmp_path / "work"
    (work / "docs" / "_static").mkdir(parents=True)
    module = _load()
    monkeypatch.setattr(module, "ROOT", work)
    monkeypatch.setattr(module, "MARK", work / "docs" / "_static" / ".docs-assets-sha")
    lock = work / "docs" / "assets.lock"
    lock.write_text(f"# c\nrepo https://example.invalid/none.git\nsha {sha}\n")
    monkeypatch.setattr(module, "LOCK", lock)
    monkeypatch.setenv("ANNZARRO_DOCS_ASSETS_REPO", str(assets))
    original = module.read_lock
    monkeypatch.setattr(module, "read_lock", lambda path=lock: original(path))
    return module, work, sha


def test_the_script_fetches_the_pinned_commit_and_is_idempotent(tree, capsys):
    module, work, sha = tree
    assert module.main([]) == 0
    assert (work / "docs" / "_static" / "screens" / "user-guide" / "a.png").read_bytes() == b"png-a"
    assert (work / "docs" / "_static" / "figures" / "f.svg").read_text() == "<svg/>"
    assert module.main(["--check"]) == 0
    # a second run changes nothing, even a local retake that is not pushed yet
    (work / "docs" / "_static" / "screens" / "user-guide" / "a.png").write_bytes(b"retake")
    assert module.main([]) == 0
    assert "already in place" in capsys.readouterr().out
    assert (work / "docs" / "_static" / "screens" / "user-guide" / "a.png").read_bytes() == b"retake"
    assert module.main(["--force"]) == 0
    assert (work / "docs" / "_static" / "screens" / "user-guide" / "a.png").read_bytes() == b"png-a"


def test_check_fails_before_the_fetch(tree):
    module, work, sha = tree
    assert module.main(["--check"]) == 1


def test_a_failed_fetch_stops_loudly(tree, monkeypatch, tmp_path):
    module, work, sha = tree
    monkeypatch.setenv("ANNZARRO_DOCS_ASSETS_REPO", str(tmp_path / "nowhere"))
    with pytest.raises(SystemExit) as caught:
        module.main([])
    assert "git fetch" in str(caught.value)
    assert not (work / "docs" / "_static" / "screens").exists()


def test_a_lock_without_a_full_sha_is_refused(tmp_path):
    lock = tmp_path / "assets.lock"
    lock.write_text("repo https://example.invalid/x.git\nsha abc123\n")
    with pytest.raises(SystemExit):
        _load().read_lock(lock)
