"""The dataset browser's mode ``several``: the user ticks datasets, and nothing is opened, whatever they press.

Needs Playwright with Chromium; skipped without it, or failed when ANNZARRO_REQUIRE_BROWSER=1.
"""
import pytest

from annzarro.tests.e2e.dsb_servers import Session, server  # noqa: F401  (fixture)
from annzarro.tests.ui_helpers import BROWSER, browser_row, close_browser, open_browser, open_dataset

ASK = """async ({ given, max, refuse, slow }) => {
  const { chooseDatasets } = await import(new URL('static/js/utils/dataset-choosing.js', document.baseURI).href);
  window.__asked = [];
  window.__closed = false;
  chooseDatasets({
    title: 'Choose datasets for "Plots"', note: 'It will see the structure of each.', given, givenWords: 'has it already', max,
    action: (n) => (n === 1 ? 'Add 1 dataset' : `Add ${n} datasets`),
    accept: async (paths) => {
      window.__asked.push(paths);
      if (slow) await new Promise((r) => setTimeout(r, 300));
      const refused = paths.filter((p) => refuse.some((end) => p.endsWith(end)));
      return refused.length ? { refused, message: 'Nothing was added: one dataset cannot be opened.' } : null;
    },
  }).then(() => { window.__closed = true; });
}"""
STATE = "() => { const d = window.annzarro.getDataset(); return [d.status, d.path]; }"


@pytest.fixture
def shown(server):  # noqa: F811
    base, data = server
    s = Session(base)
    yield s, data
    try:
        assert not s.errors, s.errors
    finally:
        s.close()


def ask(page, given=(), max=50, refuse=(), slow=False):
    page.evaluate(ASK, {"given": list(given), "max": max, "refuse": list(refuse), "slow": slow})
    page.wait_for_selector(f"{BROWSER}.show #dsb-table tbody tr")
    # Recent may be the first place: this is about the data directory
    page.click("#dsb-places [data-place=root]")
    browser_row(page, "/short.zarr").first.wait_for()


def name(page, suffix):
    return browser_row(page, suffix).first.locator(".dsb-name")


def ticked(page, suffix):
    return name(page, suffix).get_attribute("aria-checked")


def test_ticks_stay_while_the_user_looks_around_and_are_given_together(shown):
    s, data = shown
    page = s.page
    ask(page)
    assert page.inner_text("#dataset-browser-title") == 'Choose datasets for "Plots"'
    assert "It will see the structure of each." in page.inner_text("#dataset-browser-banner")
    assert page.is_disabled("#dsb-several-give")
    name(page, "/data/short.zarr").click()
    assert ticked(page, "/data/short.zarr") == "true"
    name(page, "/projects").click()
    name(page, "/projects/liver").click()
    name(page, "/liver/deep_store.zarr").click()
    page.click("#dsb-places [data-place=root]")
    browser_row(page, "/data/short.zarr").wait_for()
    assert ticked(page, "/data/short.zarr") == "true"
    assert page.inner_text(".dsb-several-count") == "2 datasets chosen" and page.inner_text("#dsb-several-give") == "Add 2 datasets"
    page.click("#dsb-several-give")
    page.wait_for_function("() => window.__closed")
    assert page.evaluate("() => window.__asked") == [[f"{data}/short.zarr", f"{data}/projects/liver/deep_store.zarr"]]


def test_space_and_enter_tick_and_nothing_is_ever_opened(shown):
    s, data = shown
    page = s.page
    open_dataset(page, f"{data}/other_small.zarr")
    before = page.evaluate(STATE)
    ask(page)
    name(page, "/data/short.zarr").focus()
    page.keyboard.press("Space")
    assert ticked(page, "/data/short.zarr") == "true"
    page.keyboard.press("Enter")
    assert ticked(page, "/data/short.zarr") == "false", "Enter does what a click does here, and opens nothing"
    name(page, "/data/short.zarr").dblclick()
    assert ticked(page, "/data/short.zarr") == "false", "two clicks are two ticks"
    page.fill("#dsb-search", "short")
    page.press("#dsb-search", "Enter")
    assert page.inner_text(".dsb-several-count") == "No dataset chosen", "Enter in the search field ticks nothing"
    assert page.is_visible(BROWSER) and page.evaluate(STATE) == before
    page.click("#dsb-several-cancel")
    page.locator(BROWSER).wait_for(state="hidden")
    assert page.evaluate("() => window.__asked") == [] and page.evaluate(STATE) == before


def test_no_path_no_url_and_no_file_dialog_in_this_mode_and_all_of_them_after_it(shown):
    s, data = shown
    page = s.page
    ask(page)
    assert page.locator(".dsb-crumb-edit").count() == 0 and page.is_hidden("#dsb-open-native")
    page.locator(f"{BROWSER} .modal-header").click()
    page.keyboard.press("Control+l")
    page.focus("#dsb-refresh")
    page.keyboard.press("/")
    assert page.is_hidden("#dsb-pathform")
    page.fill("#dsb-search", f"{data}/short.zarr")
    assert page.locator(".dsb-row-path").count() == 0
    page.press("#dsb-search", "Enter")
    assert page.is_visible(BROWSER)
    close_browser(page)
    open_browser(page)
    assert page.locator(".dsb-several").count() == 0 and page.locator(".dsb-crumb-edit").count() == 1
    assert page.inner_text("#dataset-browser-title") == "Open a dataset"
    assert page.locator("#dsb-table [role=checkbox]").count() == 0


def test_what_it_has_is_fixed_and_the_most_is_kept(shown):
    s, data = shown
    page = s.page
    ask(page, given=[f"{data}/other_small.zarr"], max=2)
    assert ticked(page, "/other_small.zarr") == "true" and "has it already" in browser_row(page, "/other_small.zarr").inner_text()
    name(page, "/other_small.zarr").click(force=True)          # Playwright waits for what is aria-disabled
    assert ticked(page, "/other_small.zarr") == "true"
    name(page, "/data/short.zarr").click()
    third = browser_row(page, "BR_2453_v3layout_PILOT_not_for_annotation.zarr").locator(".dsb-name")
    third.click(force=True)
    assert third.get_attribute("aria-checked") == "false" and third.get_attribute("aria-disabled") == "true"
    assert "2 is the most there can be" in page.inner_text(".dsb-several-count")


def test_a_refused_dataset_loses_its_tick_and_the_next_press_goes_on_without_it(shown):
    s, data = shown
    page = s.page
    ask(page, refuse=["other_small.zarr"])
    name(page, "/data/short.zarr").click()
    name(page, "/other_small.zarr").click()
    page.click("#dsb-several-give")
    page.wait_for_function("() => document.querySelector('.dsb-several-said').textContent")
    assert page.inner_text(".dsb-several-said") == "Nothing was added: one dataset cannot be opened."
    assert ticked(page, "/other_small.zarr") == "false" and "cannot be opened" in browser_row(page, "/other_small.zarr").inner_text()
    assert ticked(page, "/data/short.zarr") == "true"
    page.click("#dsb-several-give")
    page.wait_for_function("() => window.__closed")
    assert page.evaluate("() => window.__asked")[1] == [f"{data}/short.zarr"]


def test_a_double_press_is_one_choice(shown):
    s, _ = shown
    page = s.page
    ask(page, slow=True)
    name(page, "/data/short.zarr").click()
    page.dblclick("#dsb-several-give")
    page.wait_for_function("() => window.__closed")
    assert len(page.evaluate("() => window.__asked")) == 1


def test_two_datasets_of_one_name_show_their_paths(shown):
    s, data = shown
    page = s.page
    ask(page)
    page.fill("#dsb-search", "short.zarr")
    browser_row(page, "/projects/liver/short.zarr").wait_for(timeout=30_000)
    for path in (f"{data}/short.zarr", f"{data}/projects/liver/short.zarr"):
        assert path in browser_row(page, path).inner_text().replace("\u200b", "")
    name(page, "/projects/liver/short.zarr").click()
    assert ticked(page, "/data/short.zarr") == "false", "the other one of this name"
