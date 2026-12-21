# News fragments

Every change a user can notice adds one file here. Nobody edits `CHANGELOG.md` for an unreleased
change: parallel branches would conflict on it every time. At a release `bump_version.py` composes
the fragments into the `## X.Y.Z (date)` section and deletes them.

## The file

`changelog.d/<slug>.<added|changed|fixed>.md`

- `<slug>` is a short lower-case name for the change (`legend-length`, `settings-window`), made of
  `a-z`, `0-9`, `-`, `_` and `.`. Two branches must not pick the same one.
- The part before `.md` says where the entry goes: `added` (something you can now do), `changed`
  (something that behaves differently, or an upgrade note), `fixed` (a wrong behaviour that is right now).
- The file holds only the entry's text, as Markdown. It may span lines. The leading `- ` is optional.

## How to write it

- Say what the user sees, not what the code does. Give a measured number where there is one.
- Start with one bold sentence that names the change, then the details, as the entries in
  `CHANGELOG.md` do: `**Clicking a bar in a 3D plot no longer opens Save as grouping.** In 3D ...`
- Say what changes on upgrade, and what to do about it, when something does.
- UI names in US spelling and in bold (**Plot options**); prose in British spelling.
- Tests, CI and refactors need no fragment.

## Look at the result

    python scripts/changelog.py --preview

prints the section the next release will have. The docs page *Changelog* shows it under Unreleased.
