"""Compatibility-corpus entries for the Cell Count Plot, built by clicking in the release's own UI (make_corpus.py drivers).

Each function takes (page, version) with the page opened on fixture_small.zarr and leaves panels on screen; the release
writes the stored form when make_corpus.py saves the panel set. Nothing here composes a panel configuration: panels are
created from the chooser, and every setting is a click or a choice in a control of the panel (Mode select, the axis
selects, the Height menu, the statistic menu, the density row, the Color and Plot Options pop-overs). Read-only page
state is used only to wait for a panel and to list what a menu offers.
"""
from annzarro.tests.compat.make_corpus import Skip

WAIT = 60000


def _tile(pid):
    return f'.tile[data-tile-id="{pid}"]'


def _create_panel(page, panel_type):
    before = sorted(page.evaluate("() => window.PanelManager.getAllPanels().map(p => p.getId())"))
    option = f".tile-selector .panel-type-option[data-type='{panel_type}']"
    if not page.locator(option).count() and page.locator(".tile .tile-split-h").count():
        page.locator(".tile .tile-split-h").last.click()
    page.wait_for_selector(option, state="visible", timeout=30000)
    page.locator(option).first.click()
    page.wait_for_function(
        "([t, b]) => window.PanelManager.getPanelsByType(t).some(p => !b.includes(p.getId()))", arg=[panel_type, before],
        timeout=30000)
    return page.evaluate(
        "([t, b]) => window.PanelManager.getPanelsByType(t).map(p => p.getId()).find(id => !b.includes(id))",
        [panel_type, before])


def _config(page, pid):
    return page.evaluate("(id) => window.PanelManager.getPanel(id).getConfig()", pid)


def _settle(page, pid):
    """The panel has stopped loading or counting."""
    page.wait_for_timeout(800)
    page.wait_for_function(
        "(s) => { const p = document.querySelector(s + ' .ccnt-panel'); return p && !['loading', 'computing', 'counting'].includes(p.dataset.state); }",
        arg=_tile(pid), timeout=WAIT)
    page.wait_for_timeout(400)


def _new(page, mode=None):
    pid = _create_panel(page, "cell-count")
    p = _tile(pid)
    page.wait_for_selector(f"{p} .ccnt-panel[data-state]", timeout=30000)
    _settle(page, pid)
    if mode:
        page.select_option(f"{p} select.ccnt-mode", mode)
        _settle(page, pid)
    return pid


def _axis(page, pid, row, kind, key=None, column=None):
    """Pick an input row's source in its three selects (type, key, column), as a user does."""
    p = _tile(pid)
    base = f"{p} [data-row='{row}']"
    page.select_option(f"{base} .axis-type-select", kind)
    for cls, value in (("axis-key-select", key), ("axis-column-select", column)):
        if value is None:
            continue
        sel = f"{base} .{cls}"
        page.wait_for_function(
            "([s, v]) => { const e = document.querySelector(s); return e && !e.disabled && [...e.options].some(o => o.value === v); }",
            arg=[sel, value], timeout=30000)
        page.select_option(sel, value)
    _settle(page, pid)


def _value_menu(page, pid):
    """The Height or Color entries the release offers: [value]. 0.8.0 has a select, 0.9.0 the method menu."""
    p = _tile(pid)
    sel = page.locator(f"{p} select.ccnt-value")
    if sel.count():
        return sel.evaluate("(s) => [...s.options].filter(o => !o.disabled).map(o => o.value)")
    page.click(f"{p} button.ccnt-value")
    page.wait_for_selector("[role=menuitem][data-agg]", state="visible")
    out = page.evaluate("() => [...document.querySelectorAll('[role=menuitem][data-agg]')].filter(i => !i.disabled && i.getAttribute('aria-disabled') !== 'true').map(i => i.dataset.agg)")
    page.keyboard.press("Escape")
    page.wait_for_selector("[role=menuitem][data-agg]", state="detached")
    return out


def _choose_value(page, pid, value):
    p = _tile(pid)
    sel = page.locator(f"{p} select.ccnt-value")
    if sel.count():
        sel.select_option(value)
    else:
        page.click(f"{p} button.ccnt-value")
        page.locator(f"[role=menuitem][data-agg='{value}']").click()
    _settle(page, pid)


def _stat_menu(page, pid):
    p = _tile(pid)
    page.click(f"{p} button.ccnt-measure-stat")
    page.wait_for_selector("[role=menuitem][data-agg]", state="visible")
    out = page.evaluate("() => [...document.querySelectorAll('[role=menuitem][data-agg]')].map(i => [i.dataset.agg, !!i.disabled || i.getAttribute('aria-disabled') === 'true'])")
    page.keyboard.press("Escape")
    page.wait_for_selector("[role=menuitem][data-agg]", state="detached")
    return out


def _choose_stat(page, pid, stat):
    p = _tile(pid)
    page.click(f"{p} button.ccnt-measure-stat")
    item = page.locator(f"[role=menuitem][data-agg='{stat}']")
    item.wait_for(state="visible")
    item.click()
    _settle(page, pid)


def _gene_source(page, pid):
    """The measure's source: the row offers the X layer and the focused gene (GENE000) as it opens; the lock button keeps it."""
    p = _tile(pid)
    base = f"{p} [data-row='measure']"
    page.wait_for_selector(f"{base} .axis-type-select", state="visible", timeout=30000)
    if page.eval_on_selector(f"{base} .axis-type-select", "e => e.value") != "layer":
        page.select_option(f"{base} .axis-type-select", "layer")
    page.wait_for_function("(b) => { const e = document.querySelector(b + ' .axis-column-select'); return e && !e.disabled && e.options.length > 0; }",
                           arg=base, timeout=30000)
    page.click(f"{base} .axis-lock-btn")
    _settle(page, pid)


def _bars(page, split=None):
    pid = _new(page)
    _axis(page, pid, "x", "obs", "cell_type")
    if split:
        _axis(page, pid, "split", "obs", split)
    return pid


# ----------------------------------------------------------------------------------------------------------------- 1

def measures(page, version):
    """One bar panel per measure the Height menu holds: Count, each Fraction base, and each statistic of a gene."""
    first = _bars(page, "leiden")
    values = _value_menu(page, first)
    stats = None
    done = []
    for i, value in enumerate(values):
        pid = first if i == 0 else _bars(page, "leiden")
        _choose_value(page, pid, value)
        done.append(value)
        if value != "stat":
            continue
        _gene_source(page, pid)
        stats = [s for s, off in _stat_menu(page, pid) if not off]
        for j, stat in enumerate(stats):
            sp = pid if j == 0 else _bars(page, "leiden")
            if j:
                _choose_value(page, sp, "stat")
                _gene_source(page, sp)
            _choose_stat(page, sp, stat)
            if stat in ("fraction_of_cells", "mean_expressing"):
                p = _tile(sp)
                page.click(f"{p} button.ccnt-measure-stat")
                page.wait_for_selector("input[data-field='above']", state="visible")
                page.fill("input[data-field='above']", "0.5")
                page.press("input[data-field='above']", "Enter")
                page.keyboard.press("Escape")
                _settle(page, sp)
    print(f"cell-count-measures {version}: values {done}, statistics {stats}")
    print("  stored:", sorted({(c.get('value') or {}).get('kind', 'count') + ':' + str((c.get('measure') or {}).get('stat', c.get('value', {}).get('base', '')))
                               for c in (_config(page, i) for i in page.evaluate("() => PanelManager.getPanelsByType('cell-count').map(p => p.getId())"))}))


# ----------------------------------------------------------------------------------------------------------------- 2

def _perturb(page, surface, seen):
    """Set every enabled control of an open pop-over to a value other than the one it shows; return what was changed."""
    page.evaluate("(s) => document.querySelectorAll(s + ' details').forEach(d => { d.open = true; })", surface)
    info = page.evaluate("""(s) => [...document.querySelectorAll(s + ' input, ' + s + ' select')].map((e, i) => ({
        i, tag: e.tagName, type: e.type, opt: e.dataset.option || e.dataset.field || e.id || e.className, disabled: e.disabled,
        visible: !!e.offsetParent, value: e.value, checked: e.checked, min: e.min, max: e.max, step: e.step,
        options: e.tagName === 'SELECT' ? [...e.options].filter(o => !o.disabled).map(o => o.value) : null}))""", surface)
    changed = []
    for c in info:
        if c["disabled"] or not c["visible"] or c["type"] in ("radio", "button", "file", "search", "color"):
            continue
        loc = page.locator(f"{surface} input, {surface} select").nth(c["i"])
        try:
            if c["tag"] == "SELECT":
                other = [o for o in c["options"] if o != c["value"]]
                if not other:
                    continue
                loc.select_option(other[-1] if len(other) > 1 else other[0])
                changed.append((c["opt"], c["value"], other[-1] if len(other) > 1 else other[0]))
            elif c["type"] == "checkbox":
                loc.set_checked(not c["checked"])
                changed.append((c["opt"], c["checked"], not c["checked"]))
            elif c["type"] in ("number", "text", "range"):
                lo = float(c["min"]) if c["min"] not in ("", None) else None
                hi = float(c["max"]) if c["max"] not in ("", None) else None
                try:
                    now = float(c["value"])
                except ValueError:
                    continue
                new = now * 0.5 + (0.1 if now == 0 else 0)
                if lo is not None and hi is not None:
                    new = lo + (hi - lo) * 0.6 if abs(now - (lo + (hi - lo) * 0.6)) > 1e-9 else lo + (hi - lo) * 0.4
                new = round(new, 3)
                if c["type"] == "range":
                    loc.evaluate("(e, v) => { e.value = v; e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); }", str(new))
                else:
                    loc.fill(str(new))
                    loc.press("Enter")
                changed.append((c["opt"], c["value"], new))
        except Exception as exc:                                 # a control that a change of another hid or disabled
            changed.append((c["opt"], "skipped", repr(exc)[:80]))
    seen.extend(changed)
    return changed


def density(page, version):
    pid = _new(page, "density2d")
    p = _tile(pid)
    _axis(page, pid, "x", "obsm", "X_umap", "0")
    _axis(page, pid, "y", "obsm", "X_umap", "1")
    _axis(page, pid, "split", "obs", "cell_type")
    seen = []
    # the density row: Smoothing, Scale by level size, and every layer (Image, Lines, Fill, Points) in turn
    page.fill(f"{p} input.ccnt-adjust", "1.5")
    page.press(f"{p} input.ccnt-adjust", "Enter")
    _settle(page, pid)
    if page.locator(f"{p} input.ccnt-bysize").count():
        page.check(f"{p} input.ccnt-bysize")
        _settle(page, pid)
    layers = page.evaluate("(s) => [...document.querySelectorAll(s + ' input.ccnt-layer')].map(e => [e.dataset.layer, e.checked])", p)
    for key, on in layers:                       # every layer on; the order puts the last one on before none could be left
        if not on:
            page.check(f"{p} input.ccnt-layer--{key}")
            _settle(page, pid)
    # the Color pop-over (color map, palette, density range) and Plot Options (points, 3D, the shared plot fields)
    for button, name in ((".ccnt-color-btn", "color"), (".ccnt-options-btn", "plot-options")):
        page.click(f"{p} {button}")
        surface = f"[data-popover='{name}']"
        page.wait_for_selector(surface, state="visible", timeout=10000)
        page.wait_for_timeout(500)
        seen.extend([(name, "—", "opened")])
        _perturb(page, surface, seen)
        page.keyboard.press("Escape")
        _settle(page, pid)
    print(f"cell-count-density {version}: layers {layers}, controls changed {seen}")
    print("  stored:", _config(page, pid))


ENTRIES = {
    "cell-count-measures": measures,
    "cell-count-density": density,
}
