"""Two plots and a table, a change of the user's with its entry, and the Undo and Redo buttons."""
import base64
import json
import urllib.parse

from annzarro.tests.browser.test_memory_guard import STORE
from annzarro.tests.browser.test_plot_options import A, B, DRAWN, _cfgs, _change, _menu
from annzarro.tests.ui_helpers import wait_until_settled

T = "cell-table-T"
FILTER = {"logic": "AND", "criteria": [{"condition": ">", "data": "total_counts", "origData": "obs_total_counts_main", "type": "num", "value": ["1"]}]}
CAN = "(id) => document.getElementById(id).getAttribute('aria-disabled') !== 'true'"


def _begin(page, server):
    """Two plots and a table with a filter, drawn and at rest."""
    table = {"id": T, "title": "Cells", "columns": [{"type": "obs", "key": "total_counts", "column": ""}], "searchBuilderConfig": FILTER}
    layout = {"v": 1, "hierarchy": [{"type": "split", "direction": "horizontal", "panes": [{"percentage": 34}, {"percentage": 33}, {"percentage": 33}],
                                     "children": [{"type": "tile", "id": i, "controlsVisible": True} for i in (A, B, T)]}],
              "controlState": {i: True for i in (A, B, T)}, "panelConfigs": {**_cfgs(), T: table}}
    view = base64.urlsafe_b64encode(json.dumps({"v": 1, "subset": None, "layout": layout}).encode()).decode().rstrip("=")
    page.goto(f"{server}/?dataset_path={urllib.parse.quote(STORE, safe='/')}#view={view}")
    for pid in (A, B):
        page.wait_for_function(DRAWN, arg=pid, timeout=60000)
    wait_until_settled(page)
    page.wait_for_function("() => (history.state || {}).azPage && location.hash.startsWith('#view=z1.')", timeout=30000)


def _made(page, act):
    """`act` is a change of the user's: it has its entry."""
    n = page.evaluate("() => navigation.entries().length")
    act()
    page.wait_for_function("(n) => navigation.entries().length === n + 1", arg=n, timeout=20000)
    wait_until_settled(page)


def _font(page, pid, value):
    _menu(page, pid, "text")
    _change(page, f"#font-size-{pid}", value)


def _press(page, way):
    page.wait_for_function(CAN, arg=f"view-{way.lower()}", timeout=20000)
    page.click(f"#view-{way.lower()}")
