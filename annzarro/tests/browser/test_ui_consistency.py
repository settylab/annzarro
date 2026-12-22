"""The same thing is done the same way (UI audit, 2026-12-20). Each test holds one rule on the live page:

- what acts on a click takes the keyboard: the cards of Create new panel are buttons, and a table's cell name answers Enter;
- a choice's label is one run of text (the Cell Grouping's "Collect into");
- a checkbox or radio has one size, with Bootstrap's class or without;
- the button of an open pop-over has one look (Plot options had its own).

Needs Playwright with Chromium; skipped otherwise, unless ANNZARRO_REQUIRE_BROWSER=1 (set in CI).
"""
import os
import urllib.parse

import pytest

from annzarro.tests.browser.loading_helpers import make_link, start_server

if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
    import playwright.sync_api as playwright  # noqa: E402
else:
    playwright = pytest.importorskip("playwright.sync_api")

LOOK = "e => { const s = getComputedStyle(e); return [s.backgroundColor, s.color, s.borderTopColor].join(' | '); }"


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root, proc, data = start_server(tmp_path_factory)
    yield root, data
    proc.terminate()
    proc.wait(10)


@pytest.fixture
def page():
    with playwright.sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(viewport={"width": 1400, "height": 950})
            context.set_default_timeout(30000)
            yield context.new_page()
        finally:
            browser.close()


def _open(page, server, ids):
    root, data = server
    page.goto(make_link(root, data / "fixture_small.zarr", ids))
    for i in ids:
        page.locator(f'.tile[data-tile-id="{i}"]').wait_for()


def test_the_cards_of_create_new_panel_take_the_keyboard(page, server):
    root, data = server
    page.goto(f"{root}/?dataset_path={urllib.parse.quote(str(data / 'fixture_small.zarr'), safe='/')}")
    card = page.locator(".panel-type-option[data-type='cell-count']")
    card.wait_for()
    assert card.evaluate("e => e.tagName") == "BUTTON"
    assert page.locator(".panel-type-option").evaluate_all("all => all.every(e => e.tabIndex === 0)")
    card.focus()
    page.keyboard.press("Enter")
    page.locator(".tile[data-tile-id^='cell-count']").wait_for()


def test_a_cell_name_in_a_table_answers_enter(page, server):
    _open(page, server, ("cell-table-C",))
    name = page.locator(".tile .entity-index-value").nth(3)
    name.wait_for()
    wanted = name.get_attribute("data-entity")
    assert wanted and page.locator("#focused-cell").input_value() != wanted
    name.focus()
    assert name.evaluate("e => document.activeElement === e")
    page.keyboard.press("Enter")
    page.wait_for_function("w => document.getElementById('focused-cell').value === w", arg=wanted)


def test_collect_into_is_one_run_of_text(page, server):
    _open(page, server, ("cell-grouping-G",))
    page.locator(".tile .cgrp-settings-btn").click()
    label = page.locator("[data-popover='settings'] .cgrp-smallmode-opt", has_text="Collect into")
    label.wait_for()
    # the radio and ONE element holding the words and the name: as two flex children they stood in two narrow columns
    assert label.evaluate("e => [...e.children].map(c => c.tagName)") == ["INPUT", "SPAN"]
    assert label.locator("> span").inner_text().startswith("Collect into ")


def test_a_bare_checkbox_is_the_size_of_a_bootstrap_one(page, server):
    _open(page, server, ("cell-count-K",))
    page.select_option(".tile .ccnt-mode", "pie")
    bare = page.locator(".tile input.ccnt-ring")
    bare.wait_for(state="attached")
    page.locator(".tile .az-plot-options-btn").click()
    styled = page.locator("[data-popover='plot-options'] input.form-check-input[type=checkbox]:visible").first
    styled.wait_for()
    size = "e => { const s = getComputedStyle(e); return [s.width, s.height]; }"
    assert bare.evaluate(size) == styled.evaluate(size) == ["14px", "14px"]


def test_plot_options_has_the_open_look_of_every_pop_over(page, server):
    _open(page, server, ("cell-plot-A", "cell-count-K"))
    looks = []
    for tile in ("cell-plot-A", "cell-count-K"):
        button = page.locator(f'.tile[data-tile-id="{tile}"] button', has_text="Plot options")
        button.click()
        page.locator("[data-popover='plot-options']").wait_for()
        page.mouse.move(5, 940)
        # the look is read once the button's colours have stopped moving
        page.wait_for_function("b => b.classList.contains('az-popover-anchor-open') && b.getAnimations().length === 0", arg=button.element_handle())
        looks.append(button.evaluate(LOOK))
        page.keyboard.press("Escape")
        page.locator("[data-popover='plot-options']").wait_for(state="detached")
    assert looks[0] == looks[1], looks
    assert 'rgba(0, 0, 0, 0)' not in looks[0], 'an open pop-over fills its button'


#: the buttons of the open dialog's footer that can be seen, in order: [text, is an outline button]
FOOTER = """() => [...document.querySelectorAll('.modal.show .modal-footer button')].filter(b => b.offsetParent !== null && !b.closest('.modal-footer-left'))
    .map(b => [b.textContent.trim(), b.classList.contains('btn-outline-secondary')])"""


def _cancel_is_last_and_outlined(page):
    buttons = page.evaluate(FOOTER)
    assert buttons and buttons[-1] == ["Cancel", True], buttons
    assert len(buttons) > 1, buttons


def test_a_dialog_puts_its_action_first_and_cancel_last_as_an_outline_button(page, server):
    _open(page, server, ("cell-plot-A",))
    for opener, dialog in (("#subset-button", "#subset-modal"), ("#btn-save-session", "#session-modal")):
        page.locator(opener).click()
        page.locator(f"{dialog}.show").wait_for()
        _cancel_is_last_and_outlined(page)
        page.locator(f"{dialog} .modal-footer button", has_text="Cancel").click()
        page.locator(dialog).wait_for(state="hidden")


@pytest.mark.asks_before_links
def test_the_link_question_puts_open_first_and_cancel_last(page, server):
    root, data = server
    page.goto(make_link(root, data / "fixture_small.zarr", ("cell-plot-A",)))
    page.locator(".modal.show #open-link-open:not([disabled])").wait_for()
    _cancel_is_last_and_outlined(page)
    assert page.evaluate(FOOTER)[0][0] == "Open"


def test_a_dialog_that_opens_withdraws_a_question_still_asked(page, server):
    _open(page, server, ("cell-plot-A",))
    page.locator("#btn-close-all").click()
    page.locator(".notification-ask").wait_for()
    page.locator("#subset-button").click()
    page.locator("#subset-modal.show").wait_for()
    # the question would lie over the dialog's corner, outside its focus: it is withdrawn, as by its cross, and nothing was closed
    page.locator(".notification-ask").wait_for(state="detached")
    assert page.locator('.tile[data-tile-id="cell-plot-A"]').count() == 1


def test_sections_add_from_and_the_load_help_are_the_shared_pop_over(page, server):
    _open(page, server, ("gene-set-G", "gene-signature-S"))
    for button, name in ((".tile .gs-sections-btn", "gs-sections"), (".tile .gsig-addfrom", "gsig-add-from")):
        page.locator(button).click()
        surface = page.locator(f"[data-popover='{name}']")
        surface.wait_for()
        # the one layer of every pop-over, the shared look of an open one's button, and Escape, which gives the focus back
        assert surface.evaluate("e => e.classList.contains('az-popover-menu') && !e.closest('.tile')")
        assert page.locator(button).evaluate("b => b.classList.contains('az-popover-anchor-open') && b.getAttribute('aria-expanded') === 'true'")
        page.keyboard.press("Escape")
        surface.wait_for(state="detached")
        assert page.locator(button).evaluate("b => document.activeElement === b")
    page.locator("#btn-load-session").click()
    page.locator("#session-modal.show").wait_for()
    page.locator("#session-help-btn").click()
    page.locator("#session-modal [data-popover='load-help'] .load-help-list").wait_for()


def test_a_toggle_that_is_on_looks_the_same_in_every_panel(page, server):
    _open(page, server, ("cell-plot-A", "cell-count-K", "cell-gene-H", "gene-set-G", "gene-signature-S"))
    on = "e => { const s = getComputedStyle(e); return [s.backgroundColor, s.color, s.borderTopColor, getComputedStyle(e, '::before').content].join(' | '); }"
    looks = {}
    for name, selector in (("Cell Plot, Equal aspect", "[id^='equal-aspect']"), ("Count Plot, Horizontal", ".ccnt-horizontal"),
                           ("Cell-Gene Plot, Swap axes", ".cgene-swap"), ("Gene Set, Auto-update", ".gs-auto"), ("Gene Signature, Up/Down", ".gsig-updown")):
        button = page.locator(f".tile {selector}").first
        button.wait_for()
        if button.get_attribute("aria-pressed") != "true":
            button.click()
        page.wait_for_function("b => b.getAttribute('aria-pressed') === 'true' && b.getAnimations().length === 0", arg=button.element_handle())
        page.mouse.move(5, 940)
        page.wait_for_function("b => !b.matches(':hover') && b.getAnimations().length === 0", arg=button.element_handle())
        button.evaluate("b => b.blur()")
        looks[name] = button.evaluate(on)
    assert len(set(looks.values())) == 1, looks
    assert '"✓"' in looks["Cell Plot, Equal aspect"], "on is said with a tick, not by colour alone"


def test_every_panel_has_one_control_size_and_one_label_look(page, server):
    """The menus, text boxes and buttons of a panel's own controls are one height with one text size, and a label has one look
    (the tables wait for their own rework)."""
    sizes, labels = {}, {}
    for tile in ("cell-plot-A", "gene-plot-B", "cell-count-K", "cell-gene-H", "cell-grouping-C", "gene-set-G", "gene-signature-S"):
        _open(page, server, (tile,))
        page.locator(".tile .ctl-bar").first.wait_for()
        found = page.evaluate("""() => {
            const seen = (e) => e.offsetParent && !e.multiple;
            const controls = [...document.querySelectorAll('.tile .ctl-bar :is(.form-select-sm, .form-control-sm, .btn-sm)')].filter(seen);
            const labels = [...document.querySelectorAll('.tile .ctl-bar :is(.ctl-label, .cgene-field__label)')].filter(seen);
            const size = (e) => `${Math.round(e.getBoundingClientRect().height)}px, text ${getComputedStyle(e).fontSize}`;
            const look = (e) => { const s = getComputedStyle(e); return [s.fontSize, s.fontWeight, s.color].join(' | '); };
            return { n: controls.length, sizes: [...new Set(controls.map(size))], labels: [...new Set(labels.map(look))] };
        }""")
        assert found["n"] > 0, f"{tile}: no control found in its bar"
        sizes[tile], labels[tile] = found["sizes"], found["labels"]
    assert all(s == ["28px, text 13px"] for s in sizes.values()), sizes
    assert len({look for looks in labels.values() for look in looks}) == 1, labels


def test_an_empty_panel_names_its_step_in_the_middle_with_the_button_that_does_it(page, server):
    _open(page, server, ("cell-count-K", "cell-grouping-C", "cell-gene-H", "gene-set-G"))
    middle = """([tile, step]) => { const t = document.querySelector(tile).getBoundingClientRect(), s = document.querySelector(tile + ' ' + step).getBoundingClientRect();
        return Math.abs((s.left + s.right) / 2 - (t.left + t.right) / 2) < t.width / 6 && s.top > t.top + 60; }"""
    count, grouping, cellgene, geneset = (f'.tile[data-tile-id="{i}"]' for i in ("cell-count-K", "cell-grouping-C", "cell-gene-H", "gene-set-G"))
    # the Count Plot: its sentence and the input it names
    go = page.locator(f"{count} .ccnt-action")
    go.wait_for()
    assert (page.inner_text(f"{count} .ccnt-state__text"), go.inner_text()) == ("Choose X to count cells.", "X ▾")
    assert page.evaluate(middle, [count, ".ccnt-state__text"])
    go.click()
    page.wait_for_function("t => document.activeElement === document.querySelector(t + ' [data-row=x] .axis-type-select')", arg=count)
    page.keyboard.press("Escape")
    # a Venn with no set: the same notice, and its button opens Add set
    page.select_option(f"{count} .ccnt-mode", "venn")
    page.wait_for_function("t => document.querySelector(t + ' .ccnt-state__text').textContent === 'Add two or more sets.'", arg=count)
    page.locator(f"{count} .ccnt-action", has_text="Add set").click()
    page.locator(f"{count} .ccnt-sets__add[aria-expanded='true']").wait_for()
    page.keyboard.press("Escape")
    # the Cell Grouping: its one step opens Add factor
    step = page.locator(f"{grouping} .cgrp-empty .az-steps li")
    assert step.count() == 1 and step.locator(".az-steps__text").inner_text() == "Add a factor to divide the cells into groups."
    assert page.evaluate(middle, [grouping, ".az-steps"])
    step.locator(".az-steps__go").click()
    page.locator(f"{grouping} .cgrp-add[aria-expanded='true']").wait_for()
    page.keyboard.press("Escape")
    # the Cell-Gene Plot: the same list, two steps
    assert page.locator(f"{cellgene} .az-steps li .az-steps__go").count() == 2
    assert page.evaluate(middle, [cellgene, ".az-steps"])
    # a Gene Set with no gene table: the button makes one, and the panel follows it
    add = page.locator(f"{geneset} .gs-bar button", has_text="Add Gene Table")
    add.click()
    page.wait_for_function("() => window.PanelManager.getPanelsByType('gene-table').length === 1")
    add.wait_for(state="detached")


def test_the_buttons_of_empty_panels_share_one_look_and_size_and_read_on_their_band(page, server):
    _open(page, server, ("cell-count-K", "cell-grouping-C", "cell-gene-H", "gene-set-G"))
    page.locator('.tile[data-tile-id="gene-set-G"] .gs-bar .az-empty-action').wait_for()
    page.locator('.tile[data-tile-id="cell-gene-H"] .az-steps .az-empty-action').first.wait_for()
    page.locator('.tile[data-tile-id="cell-count-K"] .ccnt-action').wait_for()
    looks = page.eval_on_selector_all(".az-empty-action", """bs => [...new Set(bs.filter(b => b.offsetParent && !b.dataset.browseDatasets && b.textContent)
        .map(b => { const s = getComputedStyle(b); return [s.color, s.borderColor, s.fontSize, b.offsetHeight].join(' | '); }))]""")
    assert len(looks) == 1 and looks[0].startswith("rgb(11, 94, 215)") and looks[0].endswith("| 13px | 28"), looks


def test_the_species_box_ends_where_the_selects_do(page, server):
    _open(page, server, ("gene-table-T", "gene-set-G"))
    page.locator('.tile[data-tile-id="gene-set-G"] .gs-species input').wait_for()
    rights = page.evaluate("""() => { const f = document.querySelector('.tile[data-tile-id="gene-set-G"] .gs-species');
        f.querySelector('.gs-hint').textContent = '';          // the usual case: nothing to say about the species
        return [f.querySelector('input'), f].map((e) => Math.round(e.getBoundingClientRect().right)); }""")
    assert rights[0] == rights[1], rights


def test_a_panel_with_no_dataset_offers_to_browse(page, server):
    _open(page, server, ("cell-plot-A",))
    # the screen a panel shows without a dataset (utils/no-dataset-screen.js)
    page.locator("#loading-screen-cell-plot-A").evaluate("e => { e.style.display = 'flex'; }")
    page.locator('.tile[data-tile-id="cell-plot-A"] [data-browse-datasets]').click()
    page.locator("#dataset-browser").wait_for()


def test_the_shortcuts_dialog_scrolls_its_list_and_keeps_its_title(page, server):
    _open(page, server, ("cell-plot-A",))
    page.set_viewport_size({"width": 1000, "height": 600})
    page.locator("body").press("F1")
    body = page.locator("#keyboard-shortcuts-modal .modal-body")
    body.wait_for()
    assert body.evaluate("b => b.scrollHeight > b.clientHeight && getComputedStyle(b).overflowY === 'auto'")


def test_links_and_muted_text_on_tinted_bands_and_the_hover_box_read_in_the_light_theme(page, server):
    _open(page, server, ("cell-plot-A",))
    page.locator('.tile[data-tile-id="cell-plot-A"] .js-plotly-plot .main-svg').first.wait_for()
    colours = page.evaluate("""() => { const at = (html) => { const e = document.createElement('div'); e.innerHTML = html;
            document.body.appendChild(e); const c = getComputedStyle(e.firstChild).color; e.remove(); return c; };
        return [at('<a href="#x">x</a>'), at('<button class="btn btn-link">x</button>'), at('<span class="text-muted">x</span>')]; }""")
    assert colours == ["rgb(11, 94, 215)", "rgb(11, 94, 215)", "rgb(92, 99, 106)"], colours
    box = page.eval_on_selector('.tile[data-tile-id="cell-plot-A"] .js-plotly-plot', "g => g._fullLayout.hoverlabel")
    assert box["bgcolor"] == "#ffffff" and box["font"]["color"] == "#000000", box
