"""The rows a table's filter passes, as the REAL page code computes them in a real browser: the oracle of the table vectors.

``annzarro/tests/data/reference_rows_vectors.json`` holds, for each table case, the rows the page passes. They are not computed by a
stand-in: this file builds the page's own table, headless, in headless Chromium and reads the rows back. What runs, all of it the
page's and the vendor's own files:

* jQuery 3.6.4, DataTables 1.13.4 and SearchBuilder 1.4.2 (``static/vendor/js``, each checked against the sha256 pinned in
  ``scripts/vendor-assets.json``);
* ``static/js/panels/table-utilities/table-data.js`` ``initializeDataTable(..., {headless: true})`` (the same call
  ``table-background.js`` makes for a closed table): ``searchBuilderPreDefined``, ``fastSelectConditions`` (and so
  ``fastSelectInit``: the value list of "Equals", and which option a saved value selects), ``textOnly*Conditions``,
  ``installCriteriaSearch`` / ``criteriaSearch``, ``depthLimit``, the DataTables options, and SearchBuilder's own restore
  (``Criteria.rebuild``, ``Group.rebuild``, ``isInputValid*``, the column lookup, the type fallback, the group logic);
* ``columnDefinition`` (``table-definitions.js``: the column DataTables gets, its Yes/No and its SearchBuilder type) and ``seriesOfValues``
  (``column-read.js``: numbers, Yes/No or texts, from the values as they came);
* DataTables' own type detection (a column with no ``force_type`` in the case gets the type the page would give it, read back from
  ``settings.aoColumns[i].sType``), its own cell text for a filter (null, number, entities, a boolean's ``Yes``/``No``), and
  ``rows({search: 'applied'}).indexes()``, the call ``table-background.js`` makes.

WRITER GLUE, the steps this file still makes itself (each named, nothing else is re-implemented):

* what a column's reader (``table-columns.js`` ``makeReader``) gives for a cell that is not shown: the text, the number, or ``''`` where there is
  no value. The reader itself needs ``DataManager`` and a server; a guard in ``annzarro/tests/js/reference-rows-vectors.test.mjs`` fails if it
  stops saying what is copied here;
* a case's ``force_type`` is an INPUT where it is given (passed to DataTables as the column's ``type``): a type DataTables would not
  detect for the data. A case column with none takes the detected one; the type the page gave each column is written back as its
  ``type``, for the reference to read. ``list_max`` is an input too: the line of ``searchTypeOf`` with the limit of 10000
  (``VALUE_LIST_MAX``) lowered so that ten rows reach it, guarded in the same way;
* the vendored SearchBuilder is the version pinned; ``dataTables.bootstrap5`` and ``searchBuilder.bootstrap5`` (styling only) are
  not loaded.

Needs Playwright with Chromium, and the vendored files (``static/vendor/js``, or the directory of the file named by the environment
variable ``SEARCHBUILDER_JS``); skipped otherwise, unless ``ANNZARRO_REQUIRE_BROWSER=1`` (set in CI), where a missing one is an error.

The committed vectors are READ by ``tests/agent/plotspec/test_reference_rows.py`` and ``tests/js/reference-rows-vectors.test.mjs``
without a browser. They are rewritten, after a deliberate change, in two steps (the first writes the inputs and keeps no old answer
for a changed case, the second asks the page)::

    UPDATE_VECTORS=1 node --test annzarro/tests/js/reference-rows-vectors.test.mjs
    python annzarro/tests/browser/test_reference_rows_page.py --write            # with PLAYWRIGHT_BROWSERS_PATH, and on a host
                                                                                # whose glibc runs Playwright's node (a Slurm node)
"""
import copy
import hashlib
import http.server
import json
import os
import pathlib
import sys
import threading

import pytest

try:
    from playwright.sync_api import sync_playwright
except ImportError:                                            # no Playwright: the tests skip themselves
    sync_playwright = None

ROOT = pathlib.Path(__file__).resolve().parents[3]
VECTORS = ROOT / "annzarro" / "tests" / "data" / "reference_rows_vectors.json"
VENDOR_FILES = ("jquery-3.6.4.min.js", "jquery.dataTables.min.js", "dataTables.searchBuilder.min.js")
SEARCHBUILDER = "dataTables.searchBuilder.min.js"

PAGE = """<!doctype html><html><head><meta charset="utf-8"></head><body>
<script src="/vendor/jquery-3.6.4.min.js"></script>
<script src="/vendor/jquery.dataTables.min.js"></script>
<script src="/vendor/dataTables.searchBuilder.min.js"></script>
<script type="module">
import { initializeDataTable, releaseTable } from '/static/js/panels/table-utilities/table-data.js';
import { columnDefinition } from '/static/js/panels/table-utilities/table-definitions.js';
import { seriesOfValues } from '/static/js/panels/table-utilities/column-read.js';
import { TEXT_ONLY_TYPE, TEXT_ONLY_NUM_TYPE, moreDistinctThan } from '/static/js/utils/search-builder.js';

/* WRITER GLUE: the reader of a column whose values are there, and a lowered VALUE_LIST_MAX (see the header of the test file) */
function readerOf(series) {
    const reader = { vec: series.values || null, codes: series.codes || null, categories: series.categories || null };
    reader.render = (type, i) => {
        if (reader.codes) return reader.codes[i] === series.MISSING ? '' : type === 'sort' && series.rank ? String(series.rank[reader.codes[i]]).padStart(8, '0') : reader.categories[reader.codes[i]];
        const v = reader.vec[i];
        return v !== v ? '' : v;
    };
    return reader;
}

function tableDataOf(table) {
    const data = Array.from({ length: table.n_rows }, () => ({}));
    const out = { booleans: [], held: new Map(), keys: new Set(table.columns.map((c) => c.key)) };
    const columns = table.columns.map(({ key, title, values, force_type: type, list_max: max }) => {
        const series = seriesOfValues(values);
        const reader = readerOf(series);
        const def = columnDefinition({ type: 'obs', key: title, column: '', name: title }, key, { reader, snap: series }, table.config, out);
        if (type && !series.boolean) def.type = type;
        if (max && (reader.vec ? moreDistinctThan(reader.vec, max) : reader.categories.length > max)) def.searchBuilderType = reader.vec ? TEXT_ONLY_NUM_TYPE : TEXT_ONLY_TYPE;
        return def;
    });
    return { data, columns, booleanColumns: out.booleans };
}

window.runTable = (table) => {
    const tableData = tableDataOf(table);
    const box = document.createElement('div');
    const settings = { searchBuilderConfig: table.config };
    const dt = initializeDataTable(box, tableData, settings, 'cells', { headless: true });
    let out;
    try {
        const st = dt.settings()[0];
        const types = st.aoColumns.map((c, i) => tableData.columns[i].searchBuilderType || c.sType);
        out = { rows: dt.rows({ search: 'applied' }).indexes().toArray(), types };
    } finally {
        releaseTable(dt, settings);
    }
    return out;
};

/* the conditions the builder offers a column of this type: the options of its condition list, as built */
window.conditionKeys = (type) => {
    const def = { title: 'c', searchBuilderTitle: 'c', data: 'c', render: (v, t) => v };
    if (type.startsWith('az-')) def.searchBuilderType = type; else def.type = type;
    const box = document.createElement('div');
    const settings = { searchBuilderConfig: { logic: 'AND', criteria: [{ data: 'c', origData: 'c', type }] } };
    const dt = initializeDataTable(box, { data: [{ c: 'x' }], columns: [def], booleanColumns: [] }, settings, 'cells', { headless: true });
    try {
        return window.$(box).find('.dtsb-condition option').toArray().map((o) => o.value).filter((v) => v !== '');
    } finally {
        releaseTable(dt, settings);
    }
};

window.parseNumFmt = (texts) => texts.map((t) => window.$.fn.dataTable.Criteria.parseNumFmt(t));
window.ready = true;
</script></body></html>"""


def vendor_dir():
    """The directory of the vendored js files: that of ``SEARCHBUILDER_JS``, else ``static/vendor/js``; None when they are not there."""
    named = os.environ.get("SEARCHBUILDER_JS")
    for candidate in ([pathlib.Path(named).parent] if named else []) + [ROOT / "static" / "vendor" / "js"]:
        if all((candidate / f).is_file() for f in VENDOR_FILES):
            return candidate
    return None


def find_pinned(node, path):
    if isinstance(node, list):
        return next((f for f in (find_pinned(n, path) for n in node) if f), None)
    if isinstance(node, dict):
        if node.get("path") == path and node.get("sha256"):
            return node
        return next((f for f in (find_pinned(v, path) for v in node.values()) if f), None)
    return None


def check_pins(directory):
    manifest = json.loads((ROOT / "scripts" / "vendor-assets.json").read_text())
    for name in VENDOR_FILES:
        entry = find_pinned(manifest, f"js/{name}")
        assert entry, f"scripts/vendor-assets.json pins no js/{name}"
        sha = hashlib.sha256((directory / name).read_bytes()).hexdigest()
        assert sha == entry["sha256"], f"{directory / name} is not the pinned file"


class Server:
    """The page, ``/static/`` (the checkout's) and ``/vendor/`` (the pinned files) on a local port."""

    def __init__(self, directory):
        outer = self

        class Handler(http.server.SimpleHTTPRequestHandler):
            def translate_path(self, path):
                path = path.split("?")[0]
                if path.startswith("/vendor/"):
                    return str(directory / path[len("/vendor/"):])
                return str(ROOT / path.lstrip("/"))

            def do_GET(self):
                if self.path.split("?")[0] == "/page.html":
                    body = PAGE.encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    super().do_GET()

            def log_message(self, *args):
                pass

        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}/page.html"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self):
        self.http.shutdown()


def page_answers(held):
    """What the real page answers for the vectors' inputs: ``{"tables": [(rows, types)], "condition_keys": ..., "parse_num_fmt": [...]}``."""
    directory = vendor_dir()
    check_pins(directory)
    server = Server(directory)
    errors = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                page = browser.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                logged = []
                page.on("console", lambda m: logged.append(m.text) if m.type == "error" else None)

                def fresh():
                    page.goto(server.url)
                    page.wait_for_function("() => window.ready === true", timeout=30000)

                fresh()
                tables = []
                for t in held["tables"]:
                    del logged[:]
                    ran = page.evaluate("(t) => window.runTable(t)", t)
                    failed = any("Error initializing DataTable with SearchBuilder" in m for m in logged)
                    tables.append((ran["rows"], ran["types"], failed))
                    if failed:
                        fresh()            # a build that threw leaves SearchBuilder's search function behind: nothing may reach the next case
                types = sorted(held["condition_keys"])
                keys = {ty: page.evaluate("(ty) => window.conditionKeys(ty)", ty) for ty in types}
                numbers = page.evaluate("(texts) => window.parseNumFmt(texts)", [v["text"] for v in held["parse_num_fmt"]])
            finally:
                browser.close()
    finally:
        server.close()
    assert not errors, errors
    return {"tables": tables, "condition_keys": keys, "parse_num_fmt": numbers}


def encode_number(v):
    return "NaN" if v != v else "Infinity" if v == float("inf") else "-Infinity" if v == float("-inf") else v


def with_answers(held, answers):
    """The vectors with the page's rows, the types it gave each column, its condition keys and its readings of formatted numbers."""
    now = copy.deepcopy(held)
    for t, (rows, types, failed) in zip(now["tables"], answers["tables"]):
        t["rows"] = rows
        t.pop("builder_error", None)
        if failed:
            t["builder_error"] = True
        for c, ty in zip(t["columns"], types):
            c["type"] = ty
    now["condition_keys"] = answers["condition_keys"]
    for v, n in zip(now["parse_num_fmt"], answers["parse_num_fmt"]):
        v["value"] = encode_number(float(n)) if n is not None else "NaN"
    return now


def dumps(node, level=0):
    """JSON with an indent of one space, except that a list of numbers, texts, nulls and booleans is one line (the file stays readable)."""
    pad = " " * (level + 1)
    scalar = (str, int, float, bool, type(None))
    if isinstance(node, dict):
        if not node:
            return "{}"
        body = ",\n".join(f"{pad}{json.dumps(k, ensure_ascii=False)}: {dumps(v, level + 1)}" for k, v in node.items())
        return "{\n" + body + "\n" + " " * level + "}"
    if isinstance(node, list):
        if all(isinstance(v, scalar) for v in node):
            return json.dumps(node, ensure_ascii=False)
        return "[\n" + ",\n".join(pad + dumps(v, level + 1) for v in node) + "\n" + " " * level + "]"
    return json.dumps(node, ensure_ascii=False)


def load_held():
    return json.loads(VECTORS.read_text())


def _browser_or_skip():
    if os.environ.get("ANNZARRO_REQUIRE_BROWSER") == "1":
        assert sync_playwright is not None, "Playwright is required"
        assert vendor_dir() is not None, "the vendored jQuery, DataTables and SearchBuilder are required"
    elif sync_playwright is None:
        pytest.skip("no Playwright")
    elif vendor_dir() is None:
        pytest.skip("static/vendor/js is not here (set SEARCHBUILDER_JS to the pinned file)")


def test_the_committed_table_vectors_are_what_the_real_page_answers():
    """Every table's rows, the type of every column, the condition keys of every type and the formatted-number readings."""
    _browser_or_skip()
    held = load_held()
    now = with_answers(held, page_answers(held))
    for h, n in zip(held["tables"], now["tables"]):
        assert h["rows"] == n["rows"], f"{h['name']}: committed {h['rows']}, the page {n['rows']}"
        assert [c["type"] for c in h["columns"]] == [c["type"] for c in n["columns"]], h["name"]
        assert h.get("builder_error") == n.get("builder_error"), h["name"]
    assert held["condition_keys"] == now["condition_keys"]
    assert held["parse_num_fmt"] == now["parse_num_fmt"]


def test_an_empty_saved_value_is_a_filter_the_page_applies():
    """FINDING 2, named: ``=`` with the value '' on a column of nulls and '' selects the option '' (fastSelectInit), a filled
    criterion; the page passes exactly the rows whose cell is null or ''."""
    _browser_or_skip()
    held = {"tables": [{"name": "t", "n_rows": 5, "config": {"logic": "AND", "criteria": [
        {"condition": "=", "data": "celltype", "origData": "obs_celltype", "type": "string", "value": [""]}]},
        "columns": [{"key": "obs_celltype", "title": "celltype", "values": ["B", None, "", "T", "B"]}]}],
        "condition_keys": {}, "parse_num_fmt": []}
    assert page_answers(held)["tables"][0][0] == [1, 2]


if __name__ == "__main__":
    if "--write" not in sys.argv[1:]:
        sys.exit(__doc__)
    if sync_playwright is None or vendor_dir() is None:
        sys.exit("needs Playwright and the vendored files (SEARCHBUILDER_JS)")
    held = load_held()
    VECTORS.write_text(dumps(with_answers(held, page_answers(held))) + "\n")
    print("wrote", VECTORS)
