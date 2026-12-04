"""Nothing in an address can switch the question before a link opens off (design-next/portable-links.md, Amendment 1).

The question is skipped by the reader's own tick (localStorage) or the site's setting, never by the link: whoever writes a link must not be able to
skip the reader's confirmation. So no query or fragment parameter is read for it, and no code that reads the address names the setting.
"""
import pathlib
import re

JS = pathlib.Path(__file__).resolve().parents[3] / "static" / "js"
SETTING = re.compile(r"linkConfirm|link_confirm|confirm_links|CONFIRM_LINKS|LINK_CONFIRM|confirmLinks", re.I)
ADDRESS = re.compile(r"location\.|URLSearchParams|searchParams|\bnew URL\(|\.hash\b|\.search\b")


def test_the_setting_module_does_not_touch_the_address():
    source = (JS / "utils" / "link-confirm.js").read_text()
    code = "\n".join(line for line in source.splitlines() if not line.strip().startswith(("*", "/*", "//")))
    assert not ADDRESS.search(code), "link-confirm.js reads the address: " + ADDRESS.search(code).group(0)


def test_no_line_names_the_setting_and_the_address_together():
    bad = []
    for path in sorted(JS.rglob("*.js")):
        for number, line in enumerate(path.read_text().splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith(("*", "/*", "//")):
                continue
            if SETTING.search(line) and ADDRESS.search(line):
                bad.append(f"{path.relative_to(JS)}:{number}: {stripped[:100]}")
    assert not bad, "a line reads the address near the confirmation setting:\n" + "\n".join(bad)


def test_the_link_parsers_know_no_confirmation_parameter():
    for name in ("utils/deeplink.js", "utils/portable-link.js"):
        code = "\n".join(line for line in (JS / name).read_text().splitlines() if not line.strip().startswith(("*", "/*", "//")))
        assert not SETTING.search(code), f"{name} names the confirmation setting"
