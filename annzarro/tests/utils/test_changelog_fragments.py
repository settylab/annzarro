"""News fragments (changelog.d/) compose into the release section and are checked before they can break a bump.

Nobody edits CHANGELOG.md for an unreleased change; the fragments are the entries. These tests hold the
composer (sections, order, wrapping, legacy entries, deletion at a bump) and the repository's own fragments.
"""
import hashlib
import importlib.util
import re
import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
LOG = "# Changelog\n\nIntro.\n\n## Unreleased\n{unreleased}\n## 1.0.0 (2026-01-01)\n\n- Old.\n"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _script():
    return _load("changelog", REPO / "scripts" / "changelog.py")


def _repo(tmp_path, fragments, unreleased=""):
    (tmp_path / "CHANGELOG.md").write_text(LOG.format(unreleased=unreleased))
    folder = tmp_path / "changelog.d"
    folder.mkdir()
    (folder / "README.md").write_text("How to write one.\n")
    for name, text in fragments.items():
        (folder / name).write_text(text)
    return tmp_path


# ------------------------------------------------------------------------------------------------- composer

def test_sections_come_in_order_and_entries_sort_by_file_name(tmp_path):
    root = _repo(tmp_path, {"b-two.fixed.md": "**Two.** B.\n", "a-one.fixed.md": "**One.** A.\n",
                            "z.added.md": "**Add.** Z.\n", "m.changed.md": "**Change.** M.\n"})
    assert _script().preview(root) == ("### Added\n- **Add.** Z.\n\n### Changed\n- **Change.** M.\n\n"
                                       "### Fixed\n- **One.** A.\n- **Two.** B.")


def test_a_leading_dash_is_optional_and_wrapped_lines_are_indented(tmp_path):
    root = _repo(tmp_path, {"plain.added.md": "**A.** First\nsecond line.\n",
                            "dash.added.md": "- **B.** First\n  second line.\n\n  A second paragraph.\n"})
    assert _script().preview(root) == ("### Added\n- **B.** First\n  second line.\n\n  A second paragraph.\n"
                                       "- **A.** First\n  second line.")


def test_an_empty_folder_composes_nothing(tmp_path):
    assert _script().preview(_repo(tmp_path, {})) == ""


def test_legacy_unreleased_entries_merge_with_fragments(tmp_path):
    root = _repo(tmp_path, {"new.added.md": "**New.** Fragment.\n", "fix.fixed.md": "**Fix.** Fragment.\n"},
                 unreleased="\n### Added\n- **Old.** Legacy entry.\n\n### Upgrade notes\n- **Note.** Legacy.\n")
    assert _script().preview(root) == ("### Added\n- **Old.** Legacy entry.\n- **New.** Fragment.\n\n"
                                       "### Fixed\n- **Fix.** Fragment.\n\n### Upgrade notes\n- **Note.** Legacy.")


def test_a_bad_fragment_name_or_an_empty_fragment_is_refused(tmp_path):
    changelog = _script()
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    bad_name = _repo(tmp_path / "a", {"x.improved.md": "**X.** y.\n"})
    empty = _repo(tmp_path / "b", {"x.added.md": "  \n"})
    with pytest.raises(ValueError, match="name must be"):
        changelog.preview(bad_name)
    with pytest.raises(ValueError, match="empty"):
        changelog.preview(empty)


def test_release_composes_deletes_and_dates_the_section(tmp_path):
    changelog = _script()
    root = _repo(tmp_path, {"a.added.md": "**A.** Added.\n", "f.fixed.md": "**F.** Fixed.\n"},
                 unreleased="\n### Changed\n- **C.** Legacy.\n")
    assert changelog.release("1.1.0", root, date="2026-03-04")
    text = (root / "CHANGELOG.md").read_text()
    assert [(n, d) for n, d, _ in changelog.sections(text)] == \
        [("Unreleased", None), ("1.1.0", "2026-03-04"), ("1.0.0", "2026-01-01")]
    assert changelog.sections(text)[0][2] == ""
    assert changelog.notes("1.1.0", root) == \
        "### Added\n- **A.** Added.\n\n### Changed\n- **C.** Legacy.\n\n### Fixed\n- **F.** Fixed."
    assert [p.name for p in (root / "changelog.d").iterdir()] == ["README.md"]
    assert not changelog.release("1.1.0", root)               # a rerun changes nothing
    assert (root / "CHANGELOG.md").read_text() == text


def test_release_with_no_entry_at_all_stops_and_keeps_everything(tmp_path):
    root = _repo(tmp_path, {})
    before = (root / "CHANGELOG.md").read_text()
    with pytest.raises(ValueError, match="no news fragments"):
        _script().release("1.1.0", root)
    assert (root / "CHANGELOG.md").read_text() == before


def test_the_docs_text_shows_the_preview_under_unreleased(tmp_path):
    changelog = _script()
    root = _repo(tmp_path, {"a.added.md": "**A.** Added.\n"})
    text = changelog.with_preview((root / "CHANGELOG.md").read_text(), root)
    assert [(n, b) for n, _, b in changelog.sections(text)][0] == ("Unreleased", "### Added\n- **A.** Added.")
    assert "## 1.0.0 (2026-01-01)" in text


def test_bump_version_composes_and_deletes_in_a_copy(tmp_path):
    bump = _load("bump_version", REPO / "bump_version.py")
    for rel in ("annzarro/__init__.py", "pyproject.toml", "annzarro/desktop/electron/package.json",
                "annzarro/desktop/electron/package-lock.json"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / rel, tmp_path / rel)
    _repo(tmp_path, {"a.added.md": "**A.** Added.\n"})
    changelog = bump.changelog
    assert changelog.release("9.8.7", tmp_path, date="2026-05-06")
    assert "## 9.8.7 (2026-05-06)\n\n### Added\n- **A.** Added." in (tmp_path / "CHANGELOG.md").read_text()
    assert sorted(p.name for p in (tmp_path / "changelog.d").iterdir()) == ["README.md"]


# ------------------------------------------------------------------------------------- the repository itself

def test_every_fragment_has_a_section_name_and_text():
    changelog = _script()
    for path in changelog.fragment_paths(REPO):
        changelog.fragment_kind(path)
        assert path.read_text().strip(), f"{path.name} is empty"
        assert re.fullmatch(r"[a-z0-9][a-z0-9._-]*\.(added|changed|fixed)\.md", path.name), path.name
    assert changelog.preview(REPO) is not None


def test_changelog_md_has_no_entries_under_unreleased():
    changelog = _script()
    first = changelog.sections((REPO / "CHANGELOG.md").read_text())[0]
    assert first[0] == "Unreleased"
    assert first[2] == "", ("add a news fragment in changelog.d/ (see changelog.d/README.md) "
                            "and leave CHANGELOG.md's Unreleased section empty")


# ------------------------------------------------------------------------------- released sections are history

def _git(root, *args):
    import subprocess
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8")
    return done.stdout if done.returncode == 0 else None


# Edits made after a tag before this check existed, accepted as they stand (the first 16 hex digits of the
# SHA-256 of the section body). A further edit to any of them fails like any other.
# 0.8.2: the Count Plot grouping fix shipped in 0.8.2 but was first filed under 0.8.1 (moved 2026-12-17).
# 0.5.2: the upgrade note corrected at the 0.5.3 release (in-app updates start with 0.5.3).
# 0.5.1: what Default keeps, corrected to what the release does.
ACCEPTED = {"0.8.2": "1e6c0faaca9eaef8", "0.5.2": "4364e1612ac471aa", "0.5.1": "814ac40c1dd9bf02"}


def edited_releases(root, accepted=ACCEPTED):
    """Released sections of CHANGELOG.md that differ from the same section at their tag vX.Y.Z.

    Versions with no local tag, or whose tag holds no such section, are skipped: nothing to compare.
    """
    changelog = _script()
    edited, checked = [], 0
    for name, _, body in changelog.sections((Path(root) / "CHANGELOG.md").read_text()):
        if name == "Unreleased":
            continue
        old = _git(root, "show", f"v{name}:CHANGELOG.md")
        if old is None:
            continue
        then = {n: b for n, _, b in changelog.sections(old)}
        if name in then:
            checked += 1
            if then[name] != body and accepted.get(name) != hashlib.sha256(body.encode()).hexdigest()[:16]:
                edited.append(name)
    return edited, checked


def test_a_released_section_equals_its_tag(tmp_path):
    import subprocess
    changelog_text = LOG.format(unreleased="").replace("## Unreleased\n", "## Unreleased\n\n## 1.1.0 (2026-02-01)\n\n- New.\n")
    (tmp_path / "CHANGELOG.md").write_text(changelog_text)
    for cmd in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "r"],
                ["tag", "v1.1.0"], ["tag", "v1.0.0"]):
        subprocess.run(["git", "-C", str(tmp_path), *cmd], check=True)
    assert edited_releases(tmp_path) == ([], 2)
    (tmp_path / "CHANGELOG.md").write_text(changelog_text.replace("- New.", "- New, and a late addition."))
    assert edited_releases(tmp_path) == (["1.1.0"], 2)
    (tmp_path / "CHANGELOG.md").write_text(changelog_text.replace("## 1.1.0 (2026-02-01)", "## 1.2.0 (2026-02-01)"))
    assert edited_releases(tmp_path) == ([], 1)             # no tag v1.2.0: skipped
    late = changelog_text.replace("- New.", "- New, late.")
    (tmp_path / "CHANGELOG.md").write_text(late)
    pinned = {"1.1.0": hashlib.sha256(b"- New, late.").hexdigest()[:16]}
    assert edited_releases(tmp_path, pinned) == ([], 2)     # an accepted historic edit
    (tmp_path / "CHANGELOG.md").write_text(late.replace("late.", "later."))
    assert edited_releases(tmp_path, pinned) == (["1.1.0"], 2)  # but not a further one


def test_no_released_section_of_the_repository_was_edited_after_its_tag():
    edited, checked = edited_releases(REPO)
    if not checked:
        pytest.skip("no release tags in this checkout (fetch them with git fetch --tags)")
    assert not edited, (f"CHANGELOG.md sections {edited} differ from their tags: a published release is history; "
                        "put the entry in a news fragment of the next release (changelog.d/)")
