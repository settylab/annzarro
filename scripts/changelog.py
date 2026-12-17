#!/usr/bin/env python3
"""Read and release sections of CHANGELOG.md.

Every pull request that changes what a user sees adds one news fragment,
``changelog.d/<slug>.<added|changed|fixed>.md`` (see changelog.d/README.md); nobody
edits CHANGELOG.md for an unreleased change, so parallel branches never conflict
there. ``bump_version.py`` composes the fragments (and any entry still written under
``## Unreleased``) into the release's section (``## 0.5.1 (2026-10-20)``), deletes the
fragments and leaves an empty Unreleased heading above it; the tag's build drafts the
GitHub release from the same section.

    python scripts/changelog.py --preview       # print the next release's section body
    python scripts/changelog.py notes 0.5.1     # print the section's body
    python scripts/changelog.py release 0.5.1   # fragments + Unreleased -> 0.5.1 (today)
"""

import datetime
import re
import sys
import textwrap
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
UNRELEASED = "## Unreleased"
FRAGMENTS = "changelog.d"
KINDS = ("added", "changed", "fixed")
TITLES = {kind: kind.capitalize() for kind in KINDS}
FRAGMENT_NAME = re.compile(r"^(?P<slug>[a-z0-9][a-z0-9._-]*)\.(?P<kind>[a-z]+)\.md$")
HEADING = re.compile(r"^## (?P<name>Unreleased|\d+\.\d+\.\d+)(?: \((?P<date>\d{4}-\d{2}-\d{2})\))?$")


def sections(text):
    """The level-2 sections in order: (name, date, body) with the body stripped."""
    found, name, date, lines = [], None, None, []
    for line in text.splitlines():
        match = HEADING.match(line)
        if match or line.startswith("## "):
            if not match:
                raise ValueError(f"CHANGELOG.md: heading {line!r} is neither '## Unreleased' nor '## X.Y.Z (YYYY-MM-DD)'")
            if name is not None:
                found.append((name, date, "\n".join(lines).strip()))
            name, date, lines = match["name"], match["date"], []
        elif name is not None:
            lines.append(line)
    if name is not None:
        found.append((name, date, "\n".join(lines).strip()))
    return found


def unwrap(body):
    """Join the lines of each wrapped paragraph and list item.

    GitHub renders every newline of a release body as a line break, so the
    100-column wrapping of CHANGELOG.md would show as ragged lines there.
    """
    out = []
    for line in body.splitlines():
        joins = out and out[-1] and not out[-1].startswith("#") and line.strip() \
            and not line.startswith(("#", "- ", "* ", "|"))
        if joins:
            out[-1] = f"{out[-1]} {line.strip()}"
        else:
            out.append(line)
    return "\n".join(out)


def notes(version, root=REPO):
    """The body of the section for ``version``, unwrapped for a GitHub release."""
    for name, _, body in sections((Path(root) / "CHANGELOG.md").read_text()):
        if name == version:
            if not body:
                raise ValueError(f"CHANGELOG.md: the {version} section is empty")
            return unwrap(body)
    raise ValueError(f"CHANGELOG.md has no section for {version}")


def fragment_paths(root=REPO):
    """The news fragments, sorted by file name; README.md and dotfiles are not fragments."""
    folder = Path(root) / FRAGMENTS
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir()
                  if p.is_file() and p.name != "README.md" and not p.name.startswith("."))


def fragment_kind(path):
    """The section a fragment belongs to, from its name; ValueError for a bad name."""
    match = FRAGMENT_NAME.match(path.name)
    if not match or match["kind"] not in KINDS:
        raise ValueError(f"{FRAGMENTS}/{path.name}: the name must be <slug>.<{'|'.join(KINDS)}>.md")
    return match["kind"]


def entry(text):
    """One fragment's text as a list item: ``- `` optional on input, continuation lines indented."""
    text = text.strip()
    if text.startswith(("- ", "* ")):
        text = text[2:].lstrip()
    first, _, rest = text.partition("\n")
    rest = textwrap.indent(textwrap.dedent(rest).rstrip(), "  ")
    return f"- {first.rstrip()}" + (f"\n{rest}" if rest.strip() else "")


def split_items(body):
    """A section body as {heading: [item text]}; an item starts with ``- `` at column 0."""
    groups, heading, item = {}, None, None
    for line in body.splitlines():
        if line.startswith("### "):
            heading, item = line[4:].strip(), None
            groups.setdefault(heading, [])
        elif line.startswith("- "):
            item = [line]
            groups.setdefault(heading or "", []).append(item)
        elif item is not None:
            item.append(line)
        elif line.strip():
            groups.setdefault(heading or "", []).append([line])
    return {key: ["\n".join(item).rstrip() for item in items] for key, items in groups.items()}


def compose(root=REPO, legacy=""):
    """The release body: Added, Changed, Fixed (then any other legacy heading), entries from the
    legacy Unreleased text first and then the fragments sorted by file name. "" when nothing."""
    groups = split_items(legacy)
    for path in fragment_paths(root):
        kind = fragment_kind(path)
        text = path.read_text()
        if not text.strip():
            raise ValueError(f"{FRAGMENTS}/{path.name} is empty")
        groups.setdefault(TITLES[kind], []).append(entry(text))
    order = list(TITLES.values()) + [h for h in groups if h not in TITLES.values() and h]
    parts = []
    if groups.get(""):
        parts.append("\n".join(groups[""]))
    for heading in order:
        if groups.get(heading):
            parts.append(f"### {heading}\n" + "\n".join(groups[heading]))
    return "\n\n".join(parts)


def preview(root=REPO):
    """The body the next release section would have, from the fragments and the Unreleased text."""
    path = Path(root) / "CHANGELOG.md"
    found = sections(path.read_text()) if path.exists() else []
    legacy = found[0][2] if found and found[0][0] == "Unreleased" else ""
    return compose(root, legacy)


def with_preview(text, root=REPO):
    """CHANGELOG.md text with the Unreleased body replaced by the preview (for the docs page)."""
    body = preview(root)
    found = sections(text)
    if not found or found[0][0] != "Unreleased":
        return text
    head, _, rest = text.partition(UNRELEASED)
    after = re.search(r"^## ", rest, re.M)
    tail = rest[after.start():] if after else ""
    return f"{head}{UNRELEASED}\n\n" + (f"{body}\n\n" if body else "") + tail


def release(version, root=REPO, date=None):
    """Turn the fragments and the Unreleased text into ``version``'s section, under an empty Unreleased.

    The fragments are deleted. Releasing the version that is already the newest is a no-op, so
    the bump can be rerun.
    """
    path = Path(root) / "CHANGELOG.md"
    text = path.read_text()
    found = sections(text)
    names = [name for name, _, _ in found]
    if version in names:
        if names[:2] in (["Unreleased", version], [version]):
            return False
        raise ValueError(f"CHANGELOG.md already has a section for {version}, below newer ones")
    if not found or found[0][0] != "Unreleased":
        raise ValueError("CHANGELOG.md: the first section must be '## Unreleased'")
    body = compose(root, found[0][2])
    if not body:
        raise ValueError(f"CHANGELOG.md: no news fragments in {FRAGMENTS}/ and Unreleased is empty; "
                         "say what this release changes for users")
    date = date or datetime.date.today().isoformat()
    head, _, rest = text.partition(UNRELEASED)
    after = re.search(r"^## ", rest, re.M)
    tail = rest[after.start():] if after else ""
    path.write_text(f"{head}{UNRELEASED}\n\n## {version} ({date})\n\n{body}\n\n{tail}")
    for fragment in fragment_paths(root):
        fragment.unlink()
    return True


def main(argv):
    if len(argv) == 2 and argv[1] in ("--preview", "preview"):
        try:
            print(preview())
        except ValueError as error:
            print(f"Error: {error}", file=sys.stderr)
            return 1
        return 0
    if len(argv) != 3 or argv[1] not in ("notes", "release"):
        print(__doc__)
        return 1
    try:
        if argv[1] == "notes":
            print(notes(argv[2]))
        elif release(argv[2]):
            print(f"CHANGELOG.md: Unreleased is now {argv[2]}")
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
