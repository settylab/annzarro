"""Shared steps of the "a tick keeps the list where it was" browser tests (Choose levels, the Count Plot's levels, a factor's levels).

A tick is a commit and the pop-over's body is drawn again; the scrolled list (or the pop-over body, when the list has no cap of its own) must
stay where the user had it, so neighbouring levels can be unticked one after the other, and the focus must stay on the box that was clicked.
"""

# scroll `scroller` down by `by` px and return its scrollTop and the data-ids of two neighbouring rows that are fully in view
SCROLL_AND_PICK = """([scroller, row, by]) => {
  const sc = document.querySelector(scroller);
  sc.scrollTop = by;
  const box = sc.getBoundingClientRect();
  const rows = [...document.querySelectorAll(row)].filter((li) => li.querySelector('input[type=checkbox]:not(:disabled)'));
  const inView = (li) => { const r = li.getBoundingClientRect(); return r.top >= box.top + 1 && r.bottom <= box.bottom - 1; };
  const ids = [];
  for (let i = 0; i + 1 < rows.length; i++) if (inView(rows[i]) && inView(rows[i + 1])) { ids.push(rows[i].dataset.id, rows[i + 1].dataset.id); break; }
  return { top: sc.scrollTop, max: sc.scrollHeight - sc.clientHeight, ids };
}"""

# where the scroller, the row `id` and the focus are now
VIEW = """([scroller, row, id]) => {
  const sc = document.querySelector(scroller);
  const li = [...document.querySelectorAll(row)].find((e) => e.dataset.id === id);
  const box = sc.getBoundingClientRect();
  const r = li ? li.getBoundingClientRect() : null;
  const input = li ? li.querySelector('input[type=checkbox]') : null;
  return { top: sc.scrollTop, found: !!li, inView: !!r && r.top >= box.top - 1 && r.bottom <= box.bottom + 1,
           focusOnBox: !!input && document.activeElement === input, checked: input ? input.checked : null };
}"""


def scroll_and_pick(page, scroller, row, by=120):
    """Scroll down and return (scrollTop, [id, next id]); fails when the list does not scroll (the fixture has too few levels)."""
    got = page.evaluate(SCROLL_AND_PICK, [scroller, row, by])
    assert got["max"] > 40 and got["top"] > 20 and len(got["ids"]) == 2, f"the list must scroll with two rows in view: {got}"
    return got["top"], got["ids"]


def click_box(page, row, id):
    """A real click on the level's box, at its position."""
    page.locator(f"{row}[data-id='{id}'] input[type=checkbox]").click()


def assert_kept(page, scroller, row, id, top, in_view=None):
    """After the redraw: the list is where it was, the level `in_view` (default: the clicked one; a list that sends unticked levels to its end
    passes the neighbour; False skips the check) is still in view, and the focus is on the clicked level's box."""
    got = page.evaluate(VIEW, [scroller, row, id])
    assert got["found"], f"row {id} is gone"
    assert got["checked"] is False, "the clicked level is not unticked"
    assert abs(got["top"] - top) <= 1, f"scrollTop moved from {top} to {got['top']}"
    assert got["focusOnBox"], "the focus left the clicked box"
    if in_view is False:
        return
    shown = got if in_view in (None, id) else page.evaluate(VIEW, [scroller, row, in_view])
    assert shown["inView"], f"level {in_view or id} scrolled out of view: {shown}"
