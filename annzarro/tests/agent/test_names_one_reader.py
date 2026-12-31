"""An agent's call reads cell and gene names in one place (``core.names_gateway``), whatever it asks for: every plot type's numbers and every tool run with the
files of the two indices watched; the code of the agent names no other way to read them; a store whose names are not read is asked once. Synthetic names only."""
import ast
import contextlib
import os
import sys
import threading
import time

import numpy as np
import pytest

import annzarro
from annzarro.agent import names_cache
from annzarro.agent.plotspec import evaluate
from annzarro.core import get_reader, names_gateway
from annzarro.tests import zarr_compat
from annzarro.tests.agent.plotspec import cases as cs
from annzarro.tests.agent.plotspec import numbers_helpers as nh
from annzarro.tests.agent.plotspec import store as store_module
from annzarro.tests.agent.plotspec import test_numbers_cellgene as cellgene
from annzarro.tests.agent.plotspec import test_numbers_scores as scores
from annzarro.tests.agent.plotspec.test_review_probe_tool9_scope import _ctx

# ------------------------------------------------------------------------------------------------ the watch

_seen = None                       # the reads of an index outside the gateway while a test watches, else None
_INDEX = tuple(f"{os.sep}{axis}{os.sep}_index{os.sep}" for axis in ("obs", "var"))
_META = (".zarray", ".zattrs", ".zgroup", "zarr.json")


def _in_gateway():
    frame = sys._getframe(1)
    while frame is not None:
        if frame.f_code.co_filename == names_gateway.__file__:
            return True
        frame = frame.f_back
    return False


def _hook(event, args):
    """Every file Python opens: a chunk of an index, opened by anything but the gateway (zarr opens its files in threads of its own, and here too)."""
    if _seen is not None and event == "open" and isinstance(args[0], (str, os.PathLike)):
        path = os.fspath(args[0])
        if isinstance(path, str) and any(part in path for part in _INDEX) and not path.endswith(_META) and not _in_gateway():
            _seen.append(path)


@pytest.fixture
def watched(monkeypatch):
    """``with watched() as seen``: the names read outside the gateway, of both formats; the readers' caches are off."""
    import h5py
    from annzarro.core.caching import DatasetCache
    if not getattr(sys, "_annzarro_names_hook", False):
        sys.addaudithook(_hook)                                                # cannot be removed: it does nothing while ``_seen`` is None
        sys._annzarro_names_hook = True
    monkeypatch.setattr(DatasetCache, "_get_from_cache", lambda *a, **k: None)
    real = h5py.Dataset.__getitem__

    def getitem(self, *a, **k):
        if _seen is not None and self.name.startswith(("/obs/_index", "/var/_index")) and not _in_gateway():
            _seen.append(self.name)
        return real(self, *a, **k)
    monkeypatch.setattr(h5py.Dataset, "__getitem__", getitem)

    @contextlib.contextmanager
    def watch():
        global _seen
        names_cache.clear()
        _seen = []
        try:
            yield _seen
        finally:
            _seen = None
            names_cache.clear()
    return watch


@pytest.fixture(scope="module")
def stores(tmp_path_factory):
    folder = tmp_path_factory.mktemp("one_reader")
    zarr_path = str(store_module.make_store(folder / "plot.zarr"))
    import anndata
    h5_path = str(folder / "plot.h5ad")
    anndata.read_zarr(zarr_path).write_h5ad(h5_path)
    import shutil
    import h5py
    plain = str(shutil.copy(h5_path, folder / "plain.h5ad"))                   # the index as one dataset; the anndata of today may write a group
    with h5py.File(plain, "r+") as f:
        for axis in ("obs", "var"):
            names = get_reader(h5_path).get_cell_gene_names(h5_path, "cells" if axis == "obs" else "genes")
            del f[axis]["_index"]
            f[axis].create_dataset("_index", data=names, dtype=h5py.string_dtype("utf-8")).attrs.update({"encoding-type": "string-array", "encoding-version": "0.2.0"})
    return {"zarr": zarr_path, "h5ad": h5_path, "h5ad_plain": plain}


# ------------------------------------------------------------------------------------------------ the numbers of every plot type

INDEX = {"type": "obs", "key": "_index"}


def _index_as_a_column():
    """The index asked for as if it were a column: coloured, grouped, filtered, counted."""
    return cs.panel_set("index_column", {
        "cell-plot-i": {"id": "cell-plot-i", **cs.umap(), "color": dict(INDEX)},
        "cell-grouping-i": {"id": "cell-grouping-i", "version": 1, "partitionings": [{"source": dict(INDEX)}]},
        "cell-count-i": {"id": "cell-count-i", "version": 1, "mode": "histogram", "x": {"source": dict(INDEX)}},
        "cell-count-j": {"id": "cell-count-j", "version": 1, "mode": "bar", "x": {"source": dict(INDEX)}, "y": cs.source("population")},
    })


def _counts():
    """Every mode and statistic of a Cell Count, and the panels of genes (which have no numbers of their own)."""
    def panel(panel_id, **config):
        return {"id": panel_id, "version": 1, **config}
    x, y, measure = cs.source("population"), cs.source("with_na"), {"type": "obs", "key": "measure"}
    sets = [{"source": {"type": "obs", "key": "population"}, "member": {"levels": ["c:group_a"]}},
            {"source": {"type": "obs", "key": "with_na"}, "member": {"levels": ["c:group_b"]}}]
    configs = [dict(mode="bar", x=x), dict(mode="pie", x=x), dict(mode="heatmap", x=x, y=y), dict(mode="bar", x=x, split=y, arrangement="fill"),
               dict(mode="bar", x={"source": {"type": "obs", "key": "ties"}, "binning": {"method": "categories"}}),
               dict(mode="histogram", x={"source": measure, "binning": {"method": "manual", "thresholds": [10, 40, 70]}}),
               dict(mode="upset", sets=sets), dict(mode="venn", sets=sets),
               *(dict(mode="heatmap", x=x, y=y, value={"kind": "measure"}, measure={"source": measure, "stat": stat})
                 for stat in ("mean", "zscore", "fraction_of_total")),
               dict(mode="heatmap", x=x, y=y, value={"kind": "top_level", "factor": cs.source("rare")})]
    gene = {"type": "var", "key": "_index"}
    return cs.panel_set("counts", {**{f"cell-count-{k}": panel(f"cell-count-{k}", **c) for k, c in enumerate(configs)},
                                   "gene-plot-a": panel("gene-plot-a", x=gene, y=gene, color=gene), "gene-table-a": panel("gene-table-a", columns=[gene]),
                                   "gene-set-a": panel("gene-set-a")})


DOCUMENTS = {**{c["name"]: c["document"] for c in cs.CASES}, "down": cellgene.down_document(), "boxes": cellgene.boxes_document(),
             "methods": scores.DOCUMENT, "counts": _counts(), "index": _index_as_a_column()}


def test_the_watch_sees_a_read_outside_the_gateway_and_none_of_the_gateways(watched, stores):
    """Control: without ``bounded`` the readers list names as they do for the page, and the watch says so, for each format and each method."""
    for path in stores.values():
        reader = get_reader(path)
        for read in (lambda: reader.get_cell_gene_names(path, "cells"), lambda: reader.get_cell_gene_names_at(path, "cells", np.arange(5)),
                     lambda: reader.get_obs_var("genes", path, column_names=["_index"])):
            with watched() as seen:
                read()
                assert seen, path
            with watched() as seen, names_gateway.bounded():
                read()
                assert not seen, seen


@pytest.mark.parametrize("kind", ["zarr", "h5ad", "h5ad_plain"])
def test_the_numbers_of_every_plot_type_read_no_names_outside_the_gateway(kind, watched, stores, monkeypatch):
    ran, gateway = set(), []
    for rule, function in list(evaluate.EVALUATORS.items()):
        monkeypatch.setitem(evaluate.EVALUATORS, rule, (lambda rule, f: lambda *a, **k: (ran.add(rule), f(*a, **k))[1])(rule, function))
    real = names_gateway.Index.names
    monkeypatch.setattr(names_gateway.Index, "names", lambda *a: (gateway.append(1), real(*a))[1])
    for name, document in DOCUMENTS.items():
        with watched() as seen, names_gateway.bounded():
            nh.run(document, stores[kind], strict=False)
            assert not seen, f"{name}: {sorted(set(seen))[:3]}"
    assert gateway, "the gene names of a gene table were read, in the gateway"
    from annzarro.agent import panel_schema
    drawn = {i.rpartition("-")[0] for d in DOCUMENTS.values() for i in d["view"]["layout"]["panelConfigs"]}
    assert not set(panel_schema()["panelTypes"]) - drawn, "a new panel type needs a document here"
    assert set(evaluate.EVALUATORS) - ran == NO_STEP, sorted(set(evaluate.EVALUATORS) - ran)


NO_STEP = {"count.count", "count.table", "pie.slices"}                         # no step of the builder names these (test_numbers_grids.py calls them itself)


# ------------------------------------------------------------------------------------------------ every tool

def _arguments(stored, document):
    """The arguments of each tool; every tool of the list has to be here."""
    data, ident = {"dataset": "plot.zarr"}, "0" * 32
    return {
        "pair": {"code": "AAAA-BBBB-CCCC-DDDD", "name": "x"}, "whoami": {}, "panel_schema": {}, "get_view": {},
        "describe_dataset": {**data, "stats": True}, "list_panel_sets": data, "check_panel_set": {**data, "set": stored}, "plot_spec": {**data, "set": stored},
        "propose_view": {**data, "set": document, "mode": "replace", "description": "Two plots.", "reason": "To compare."},
        "get_proposal": {"proposal": ident}, "wait_for_decision": {"proposal": ident, "seconds": 1}, "withdraw_proposal": {"proposal": ident},
        "render": {**data, "set": stored, "reason": "To look."}, "get_render": {"id": ident}, "wait_for_render": {"id": ident, "seconds": 1}, "cancel_render": {"id": ident},
        "propose_guide": {**data, "title": "Color", "controls": ["points.color"], "texts": ["Choose a gene."]}, "get_guide": {"guide": ident},
    }


@pytest.mark.parametrize("kind", ["zarr", "h5ad"])
def test_no_tool_reads_names_outside_the_gateway(kind, watched, stores, tmp_path, monkeypatch):
    import shutil
    from annzarro.server.agent import guide_tools, guides, proposal_tools, tools  # noqa: F401  guide_tools and proposal_tools register their tools
    path = str(tmp_path / ("plot." + stores[kind].rpartition(".")[2]))
    (shutil.copytree if kind == "zarr" else shutil.copy)(stores[kind], path)
    document = DOCUMENTS["dots_signature"]
    stored = store_module.store_set(path, document)[len("dataset:"):] if kind == "zarr" else document
    ctx = _ctx(path, monkeypatch, values=True)
    monkeypatch.setattr(tools, "_spend", lambda *a: None)
    monkeypatch.setattr(guides, "offered", lambda config: True)
    bounded, answered = [], set()
    arguments = _arguments(stored, document)
    if "render" not in tools.TOOLS:
        tools.register_drawing()
    assert set(tools.TOOLS) == set(arguments), "a new tool needs its arguments here"
    for name in tools.TOOLS:
        function = tools.TOOLS[name].function
        with watched() as seen:
            with monkeypatch.context() as m:
                m.setitem(tools.TOOLS, name, tools.TOOLS[name]._replace(function=lambda c, a, f=function: (bounded.append(names_gateway.active()), f(c, a))[1]))
                try:
                    tools.call(ctx, name, arguments[name])
                    answered.add(name)
                except tools.ToolError:
                    pass
            assert not seen, f"{name}: {sorted(set(seen))[:3]}"
    assert {"describe_dataset", "list_panel_sets", "check_panel_set", "plot_spec", "propose_view", "propose_guide"} <= answered, f"the tools that open the dataset answered: {answered}"
    assert bounded and all(bounded), "every tool ran under names_gateway.bounded"


# ------------------------------------------------------------------------------------------------ the code names no other way

READERS = {"get_cell_gene_names", "get_cell_gene_names_at", "iter_cell_gene_name_chunks", "name_stream", "_get_categorical_values", "string_chunks",
           "vlen_names", "ZarrArray", "H5Dataset"}
#: the libraries that open a store or an array, and AnnZarro's own functions that hand out an open one
OPENERS = {"zarr", "h5py", "anndata", "numcodecs", "tensorstore", "fsspec", "s3fs", "gcsfs", "dask",
           "open_group", "open_array", "open_consolidated", "open_dataset_by_path", "open_checked", "local_store", "store_arg", "zarr_open", "store_confine",
           "_get_root", "_get_remote_root", "_open_h5", "_open_on_disk", "_open_group", "cell_sources.root"}
#: The whole of what the agents' packages may do themselves, looked at one by one (2026-12-19). A new line needs a reason beside it.
ALLOWED = {
    os.path.join("agent", "names_cache.py"): {"name_stream"},                                          # the one reader: through core.names_gateway
    os.path.join("agent", "describe.py"): {"_open_group"},                                             # _raw_column_names: the list of the columns, no array
    os.path.join("agent", "plotspec", "evaluators", "groups.py"): {"cell_sources.root"},               # _n_shown: how many cells there are
    os.path.join("agent", "plotspec", "evaluators", "cellplot.py"): {"cell_sources.root"},             # _n_shown: how many cells there are
}


def _reaches(source):
    """``{what: [lines]}``: the ways to read names or to open a store that ``source`` names, as an import, an attribute, a name, or a string given to a call that
    looks one up (``getattr``, ``import_module``)."""
    found = {}
    for node in ast.walk(ast.parse(source)):
        said = {getattr(node, "attr", None), getattr(node, "id", None)}
        if isinstance(node, ast.Attribute) and node.attr == "root":
            said.add(f"{getattr(node.value, 'id', getattr(node.value, 'attr', None))}.root")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            module = getattr(node, "module", None) or ""
            said |= {part for alias in node.names for part in alias.name.split(".")} | set(module.split("."))
            said |= {f"{module.rpartition('.')[2]}.{alias.name}" for alias in node.names}
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in READERS:
            said.add(node.value)
        if isinstance(node, ast.Call) and {getattr(node.func, "attr", None), getattr(node.func, "id", None)} & {"getattr", "import_module", "__import__"}:
            said |= {part for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str) for part in a.value.split(".")}
        for name in said & (READERS | OPENERS):
            found.setdefault(name, []).append(node.lineno)
    return found


def test_the_agents_code_reads_names_in_one_module():
    """... and no module opens a store or an array itself, where the names could be read past it: what ``ALLOWED`` lists is all there is."""
    root = os.path.dirname(annzarro.__file__)
    files, found = 0, {}
    for folder in (os.path.join(root, "agent"), os.path.join(root, "server", "agent")):
        for at, folders, names in os.walk(folder):
            folders[:] = [f for f in folders if f != "__pycache__"]
            for name in names:
                if name.endswith(".py"):
                    path = os.path.join(at, name)
                    files += 1
                    with open(path, encoding="utf-8") as fh:
                        reached = _reaches(fh.read())
                    if reached:
                        found[os.path.relpath(path, root)] = reached
    assert files > 30, "the code was looked at"
    assert {path: set(reached) for path, reached in found.items()} == ALLOWED, f"the line of each: {found}"


@pytest.mark.parametrize("planted", ["reader.get_cell_gene_names(path, 'genes')", "getattr(reader, 'name_stream')(path, 'cells')", "from annzarro.core import string_chunks",
                                     "from annzarro.core.string_chunks import take", "read = ctx.reader.get_cell_gene_names_at",
                                     "import zarr; names = zarr.open(path)['obs']['_index'][:]", "import zarr as z", "from zarr import open as o",
                                     "import h5py; names = h5py.File(path)['obs/_index'][:]", "from h5py import File", "import anndata", "import importlib; z = importlib.import_module('zarr.storage')",
                                     "z = __import__('h5py')", "from annzarro.core import zarr_reader; zarr_reader.zarr.open(path)", "reader._get_root(dataset_path=path)['obs']",
                                     "from annzarro.core import cell_sources; s = cell_sources.root(reader, path)", "from annzarro.core.cell_sources import root", "from annzarro.core.zarr_open import open_group"])
def test_the_scan_finds_a_planted_read(planted):
    assert _reaches("def f(reader, path, ctx):\n    " + planted + "\n")


@pytest.mark.parametrize("fine", ["names_cache.names(path, 'genes')", "server.root", "kind = 'zarr'", "path.endswith('.zarr')", "with open(path) as fh: pass", "logging.root.manager"])
def test_control_the_scan_leaves_other_code_alone(fine):
    assert not _reaches("def f(path, server):\n    " + fine + "\n")


# ------------------------------------------------------------------------------------------------ what is kept, and two stores at once

def _index_store(path, names, **kw):
    """A store with ``names`` as its cell names (``kw``: of the array)."""
    root = zarr_compat.open_group(str(path), mode="w")
    for axis in ("obs", "var"):
        root.create_group(axis).attrs.update({"_index": "_index", "column-order": [], "encoding-type": "dataframe", "encoding-version": "0.2.0"})
    zarr_compat.write_strings(root["obs"], "_index", names, **kw)
    zarr_compat.write_strings(root["var"], "_index", ["g1", "g2"])
    return str(path)


@pytest.fixture
def reads(monkeypatch):
    names_cache.clear()
    made = []
    real = names_gateway.Index.names
    monkeypatch.setattr(names_gateway.Index, "names", lambda *a: (made.append(1), real(*a))[1])
    yield made
    names_cache.clear()


def test_names_that_are_not_read_are_not_asked_for_again_until_the_store_changes(tmp_path, reads):
    import numcodecs
    path = _index_store(tmp_path / "s.zarr", ["cell_1", "cell_2"], compressor=numcodecs.BZ2()) if zarr_compat.NEW_FORMAT == 2 else pytest.skip("format 2")
    for _ in range(4):
        with pytest.raises(names_gateway.NotRead):
            names_cache.names(path, "cells")
    assert len(reads) == 1, "a poll reads nothing"
    assert not names_cache._entries
    _index_store(path, ["cell_1", "cell_2"])
    assert names_cache.names(path, "cells") == {"cell_1", "cell_2"} and len(reads) == 2
    names_cache.clear(path)
    assert not names_cache._refused and not names_cache._entries


def test_a_request_that_waited_too_long_is_not_remembered_as_the_stores_answer(tmp_path, reads, monkeypatch):
    monkeypatch.setattr(names_gateway, "WAIT_S", 0.2)
    path, started, go = _index_store(tmp_path / "s.zarr", ["cell_1", "cell_2"]), threading.Event(), threading.Event()

    def hold():
        with names_gateway.turn():
            started.set()
            go.wait(30)
    thread = threading.Thread(target=hold)
    thread.start()
    started.wait(30)
    try:
        with pytest.raises(names_gateway.NotRead):
            names_cache.names(path, "cells")
        with names_gateway.bounded(), pytest.raises(names_gateway.NotRead):
            get_reader(path).get_cell_gene_names(path, "cells", disable_caching=True)
        assert not names_cache._refused and not reads
    finally:
        go.set()
        thread.join()
    assert names_cache.names(path, "cells") == {"cell_1", "cell_2"}


def test_askers_of_a_store_that_is_being_read_do_not_wait_longer_than_the_limit(tmp_path, reads, monkeypatch):
    monkeypatch.setattr(names_gateway, "WAIT_S", 0.3)
    path, started, go = _index_store(tmp_path / "s.zarr", ["cell_1", "cell_2"]), threading.Event(), threading.Event()
    real = names_cache.read_set
    monkeypatch.setattr(names_cache, "read_set", lambda *a: (started.set(), go.wait(30), real(*a))[2])
    out = []
    thread = threading.Thread(target=lambda: out.append(names_cache.names(path, "cells")))
    thread.start()
    started.wait(30)
    begun = time.monotonic()
    with pytest.raises(names_gateway.NotRead):
        names_cache.names(path, "cells")
    assert time.monotonic() - begun < 5
    go.set()
    thread.join()
    assert out == [{"cell_1", "cell_2"}] and len(reads) == 1 and names_cache.names(path, "cells") == out[0]


def test_two_stores_are_read_one_after_the_other_also_when_the_first_fails(tmp_path, reads, monkeypatch):
    paths = [_index_store(tmp_path / f"{k}.zarr", [f"cell_{k}", "other"]) for k in "ab"]
    inside, most, entered = [0], [0], threading.Barrier(2)
    real = names_cache.read_set

    def slow(path, *a):
        with names_gateway.turn():
            inside[0] += 1
            most[0] = max(most[0], inside[0])
            try:
                time.sleep(0.2)
                if path == paths[0]:
                    raise OSError("the store went away")
                return real(path, *a)
            finally:
                inside[0] -= 1
    monkeypatch.setattr(names_cache, "read_set", slow)
    out = {}

    def ask(path):
        entered.wait(30)
        try:
            out[path] = names_cache.names(path, "cells")
        except names_gateway.NotRead:
            out[path] = None
    threads = [threading.Thread(target=ask, args=(p,)) for p in paths]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert out == {paths[0]: None, paths[1]: {"cell_b", "other"}} and most == [1]
    assert not names_cache._flights and not names_cache._refused, "a store that could not be opened is asked again"


def test_the_numbers_say_why_when_the_gene_names_are_not_read(stores, monkeypatch):
    names_cache.clear()
    monkeypatch.setattr(names_cache, "NAMES_READ_LIMIT", 1 << 20)
    with names_gateway.bounded():
        answer = nh.run(DOCUMENTS["dots_signature"], stores["zarr"])
    names_cache.clear()
    assert "names_not_read" in str(answer["nodes"])


def test_the_gene_of_a_describe_says_when_the_names_are_not_read(stores, monkeypatch):
    from annzarro.agent import describe_dataset
    assert describe_dataset(stores["zarr"], gene="gene_03")["gene"]["found"] is True
    monkeypatch.setattr(names_gateway, "READ_LIMIT", 1 << 20)
    said = describe_dataset(stores["zarr"], gene="gene_03")["gene"]
    assert said["found"] is False and "not read" in said["note"]
