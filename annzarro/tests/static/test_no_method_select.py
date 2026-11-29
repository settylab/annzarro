"""Guard (H2, aggregation-hover-082.md 3.4): a choice of method is the shared method menu (ui/method-menu.js), never a native select.

A native select cannot show what an option means on hover, so the controls that choose a method through a select are the
menu's buttons: the class names stay (`cgene-scale`, `ccnt-value`, `ccnt-height3d`, `cgrp-addrow__method`, `pbc-method`) and no file
creates a `<select>` that carries one.
"""
import pathlib
import re

JS_ROOT = pathlib.Path(__file__).resolve().parents[3] / "static" / "js"

#: the class names of the controls that were selects of a family of methods
METHOD_CONTROLS = ("cgene-scale", "ccnt-value", "ccnt-height3d", "cgrp-addrow__method", "pbc-method")
#: a select made with the DOM builders of the panels: el('select', {class: '... name ...'}) or h('select', ...)
SELECT_WITH = re.compile(r"""\b(?:el|h|select)\(\s*['"]select['"]\s*,\s*\{[^}]*?class:\s*['"][^'"]*\b(%s)\b""" % "|".join(METHOD_CONTROLS))
CREATE_WITH = re.compile(r"""createElement\(\s*['"]select['"]\s*\)[^;]{0,200}?\b(%s)\b""" % "|".join(METHOD_CONTROLS))


def test_no_file_makes_a_native_select_for_a_method_control():
    found = []
    for path in sorted(JS_ROOT.glob("**/*.js")):
        if "vendor" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in (SELECT_WITH, CREATE_WITH):
            for m in pattern.finditer(text):
                found.append(f"{path.relative_to(JS_ROOT).as_posix()}: a select with the class {m.group(1)}")
    assert not found, "Choose a method with ui/method-menu.js (createMethodMenu), not a select:\n  " + "\n  ".join(found)


def test_the_guard_sees_a_select_with_one_of_the_classes():
    assert SELECT_WITH.search("const s = el('select', { class: 'form-select form-select-sm cgene-scale', aria: {} });")
    assert SELECT_WITH.search("h('select', { class: 'form-select pbc-method' })")
    assert not SELECT_WITH.search("el('button', { class: 'btn cgene-scale' })")
