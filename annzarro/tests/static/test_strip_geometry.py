"""Guard (palette unification U1): the two pickers share ONE row geometry, and it lives in static/css/strip-picker.css.

palette-picker.js and map-picker.js supply colors, counts and words. If either set a width, height, border, margin or flex on a strip,
the two kinds of row would drift apart again (they had: 64 px and 10 px with a border against 100 px and 14 px without), so
neither may write one.
"""
import pathlib
import re

JS = pathlib.Path(__file__).resolve().parents[3] / "static" / "js" / "ui"
WRAPPERS = ("palette-picker.js", "map-picker.js")
GEOMETRY = re.compile(r"\.style\.(width|height|minWidth|maxWidth|minHeight|flex|flexBasis|border\w*|margin\w*|padding\w*|cssText)\b"
                      r"|setProperty\(\s*['\"](width|height|min-width|max-width|flex|border[\w-]*|margin[\w-]*|padding[\w-]*)['\"]"
                      r"|style\.cssText|setAttribute\(\s*['\"]style['\"]")


def violations(text):
    return [m.group(0) for m in GEOMETRY.finditer(text)]


def test_the_wrappers_set_no_geometry_on_a_strip():
    found = {name: violations((JS / name).read_text()) for name in WRAPPERS}
    assert not any(found.values()), ("a wrapper sets a strip's geometry; put it in static/css/strip-picker.css (custom properties for counts are fine): "
                                     + repr({k: v for k, v in found.items() if v}))


def test_the_guard_sees_what_it_guards():
    assert violations("el.style.width = '64px';") and violations("el.style.setProperty('flex', 1)") and violations("el.style.cssText = 'x'")
    assert not violations("el.style.backgroundImage = g; el.style.setProperty('--az-strip-n', '3')")


def test_one_css_block_holds_the_row_geometry():
    css = (JS.parents[1] / "css" / "strip-picker.css").read_text()
    assert "az-strip-picker__option-strip" in css and "--az-strip-block" in css
    assert not (JS.parents[1] / "css" / "map-picker.css").exists(), "map-picker.css kept no row geometry of its own: it is gone"
