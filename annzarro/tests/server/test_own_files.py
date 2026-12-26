"""The server never reads its own files as dataset content (M2-CONTRACT 3l), whatever links point there.

Own: the state folder (run directory, grant store, panel sets, logs), the cache folder, the configuration folders and files, the
users table and the log. With links followed (the default), sign-in off and on, agents off and on, a dataset whose chunk,
attributes file or root is a link into one of them is refused on every read route and by every agent tool that reads a
dataset; no byte of the target is in an answer or the log, and no library's text. Everything else opens as before.
"""
import json
import os
import re
import shutil
import sys

import numpy as np
import pytest

from annzarro.core import store_confine
from annzarro.server.agent import limits
from annzarro.tests import zarr_compat
from annzarro.tests.server.admin_helpers import login, make_app
from annzarro.tests.server.agent_helpers import make_agent_app, make_token, state_dir_of
from annzarro.tests.server.rich_store import make_rich_store

OWN = "refusing to read AnnZarro's own files"
OUTSIDE = "refusing to read outside the data folders"
MARKER = "zz-own-marker-41d9"
#: text of a library, or of the server's own traceback: none of it belongs in an answer
LIBRARY = ("Traceback", "Errno", "reshape", "array of size", "JSONDecodeError", "Expecting value", "codec can't decode",
           "zarr.", "h5py", "HDF5", "OSError", "ExceptionGroup", "sub-exception")
METADATA = (".zarray", ".zattrs", ".zgroup", "zarr.json", ".zmetadata")
FOLDERS = ("state", "run", "panel-sets", "logs", "cache", "user-config")
FILES = ("users", "log", "rotated-log", "named-config")


@pytest.fixture(autouse=True)
def _reset():
    limits.reset()
    yield
    limits.reset()
    store_confine.configure(True, None, follow_h5ad_external_files=True)


# -- what the server owns, and a dataset that leads there ----------------------------------------------------------------

class World:
    def __init__(self, tmp_path, monkeypatch, auth, agents, **config):
        self.tmp, self.auth, self.agents = tmp_path, auth, agents
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
        self.data = tmp_path / "data"
        self.data.mkdir(exist_ok=True)
        self.state = state_dir_of(tmp_path)
        self.cache = tmp_path / "cache"
        self.named = tmp_path / "elsewhere-config" / "site.yaml"
        for folder in (self.state / "run", self.state / "panel-sets", self.state / "logs", self.cache,
                       tmp_path / "xdg" / "annzarro", self.named.parent):
            folder.mkdir(parents=True, exist_ok=True)
        self.named.write_text("server: {}\n", encoding="utf-8")
        # these tests are about links followed; the server's default refuses an .h5ad that holds links (test_h5ad_external_files.py)
        self.config = {"state_dir": str(self.state), "cache_dir": str(self.cache), "config_files": [str(self.named)],
                       "host": "127.0.0.1", "follow_h5ad_external_files": True, **config}
        self._start()

    def _start(self):
        if self.agents:
            self.app = make_agent_app(self.tmp, auth=self.auth, **self.config)
        else:
            self.app = make_app(self.tmp, auth=self.auth, **self.config)
        self.client = login(self.app, "alice") if self.auth else self.app.test_client()

    @property
    def log(self):
        return self.tmp / "app.log"

    def target(self, kind):
        """A file of the server's own of the given kind, holding the marker."""
        path = {"state": self.state / "note.json", "run": self.state / "run" / "agent-SAMPLE.json",
                "panel-sets": self.state / "panel-sets" / "alice.json", "logs": self.state / "logs" / "other.log",
                "cache": self.cache / "kept.json", "user-config": self.tmp / "xdg" / "annzarro" / "config.yaml",
                "users": self.tmp / "users" / "users.json", "log": self.log, "rotated-log": self.tmp / "app.log.1",
                "named-config": self.named}[kind]
        if kind == "users":
            table = json.loads(path.read_text(encoding="utf-8"))
            table.setdefault("alice", {})["note"] = MARKER
            path.write_text(json.dumps(table), encoding="utf-8")
        elif kind == "log":
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(MARKER + "\n")
        else:
            path.write_text(json.dumps({"secret": MARKER}), encoding="utf-8")
        return path


def _bytes_array(group, name, length):
    """An uncompressed uint8 array of ``length`` in one chunk: its chunk file is its bytes."""
    data = np.ones(length, dtype=np.uint8)
    if zarr_compat.ZARR_V3:
        group.create_array(name, data=data, chunks=(length,), compressors=None)
    else:
        group.create_dataset(name, data=data, chunks=(length,), compressor=None)


def _chunk_of(array_dir):
    files = [os.path.join(d, f) for d, _, fs in os.walk(array_dir) for f in fs if f not in METADATA]
    assert len(files) == 1, files
    return files[0]


def _relink(link, target):
    os.remove(link)
    os.symlink(target, link)


def _chunk_linked(world, target):
    """data/evil.zarr whose ``uns/leak`` chunk is a link to ``target``; the element's path and length."""
    store = make_rich_store(world.data / "evil.zarr", zarr2=True)
    root = zarr_compat.open_group(store, mode="a")
    length = os.path.getsize(target)
    _bytes_array(root["uns"], "leak", length)
    zarr_compat.consolidate(store)
    _relink(_chunk_of(os.path.join(store, "uns", "leak")), target)
    return store


def _planted(folder):
    """A whole dataset inside ``folder``, with the marker in its names, its uns and its README."""
    store = make_rich_store(os.path.join(folder, "planted.zarr"), zarr2=True)
    root = zarr_compat.open_group(store, mode="a")
    root["uns"]["title"][()] = MARKER
    for axis in ("obs", "var"):
        array = root[axis][root[axis].attrs.get("_index", "_index")]
        array[:] = np.array([f"{MARKER}-{axis}{i}" for i in range(array.shape[0])], dtype=object)
    zarr_compat.consolidate(store)
    return store


def _root_linked(world, folder_kind):
    """data/linked.zarr, a link to a whole dataset in an own folder; with ``folder_kind`` None, to one outside the data
    folders (the twin a confined server refuses)."""
    holder = world.tmp / "outside" if folder_kind is None else os.path.dirname(world.target(folder_kind))
    planted = _planted(holder)
    link = world.data / "linked.zarr"
    os.symlink(planted, link)
    return str(link)


def _twin(tmp_path, monkeypatch, auth=False, agents=False):
    """A server with links confined: what it answers for a read out of the data folders is what an own file is answered."""
    (tmp_path / "twin").mkdir()
    return World(tmp_path / "twin", monkeypatch, auth, agents, follow_symlinks_outside=False)


# -- what an answer must not hold ----------------------------------------------------------------------------------------

def _payload_bytes(response):
    """The bytes of a numeric ``data`` list, where the answer has one: a uint8 array read from a file is that file."""
    payload = response.get_json(silent=True)
    data = payload.get("data") if isinstance(payload, dict) else None
    if isinstance(data, list) and data and all(isinstance(v, int) and 0 <= v < 256 for v in data):
        return bytes(data)
    return b""


def _no_trace(response, where):
    body = response.get_data()
    assert MARKER.encode() not in body and MARKER.encode() not in _payload_bytes(response), (where, body[:300])
    text = body.decode("utf-8", "replace")
    found = [word for word in LIBRARY if word in text]
    assert not found, (where, found, text[:400])


def _no_own_path(response, world, where):
    """Neither the answer nor its headers name a file in the server's own folders."""
    text = response.get_data(as_text=True) + str(response.headers)
    for folder in (world.state, world.cache):
        assert str(folder) + os.sep not in text, (where, text[:600])


def _unordered(value):
    """``value`` with every list sorted: a listing of a folder comes in the file system's order."""
    if isinstance(value, dict):
        return {k: _unordered(v) for k, v in value.items()}
    if isinstance(value, list):
        return sorted((_unordered(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
    return value


def _answer(response, world):
    """``(status, the answer as text)`` with what differs between two worlds taken out."""
    text = response.get_data(as_text=True)
    if response.is_json:
        text = json.dumps(_unordered(response.get_json()), sort_keys=True)
    text = text.replace("&#39;", "'").replace("\\u0027", "'").replace(str(world.tmp), "TMP")
    text = re.sub(r'"size_bytes":\s*([0-9]+|null)', '"size_bytes":0', text)    # never the target's: asserted on its own
    text = re.sub(r'"link_target":\s*("[^"]*"|null),?', "", text)          # a confined read may name it; an own file is not named
    text = re.sub(r'"(modified|fingerprint|etag|checked_at|took_ms|elapsed_ms)":\s*("[^"]*"|[0-9.]+|null)', r'"\1":0', text)
    return response.status_code, text


def _as_confined(own, confined, where):
    """A refusal of the own files is answered as the confined read is (3l): the same status and words, its own sentence
    where the confined read says its sentence."""
    assert own[0] == confined[0], (where, own, confined)
    assert own[1] == confined[1].replace(OUTSIDE, OWN), (where, own, confined)


def _log_count(world):
    with open(world.log, "rb") as fh:
        return fh.read().count(MARKER.encode())


# -- every read route ----------------------------------------------------------------------------------------------------

#: (method, rule, path values, query or body): every route that reads the dataset it names. ``{ds}`` is the dataset's path.
READS = [
    ("GET", "/api/v1/data/info", {}, {}),
    ("GET", "/api/v1/data/fingerprint", {}, {}),
    ("GET", "/api/v1/data/dataset_structure", {}, {}),
    ("GET", "/api/v1/data/X", {}, {"gene": "0"}),
    ("GET", "/api/v1/data/layer/<path:layer_name>", {"layer_name": "counts"}, {"gene": "0"}),
    ("GET", "/api/v1/data/obs", {}, {}),
    ("GET", "/api/v1/data/var", {}, {}),
    ("GET", "/api/v1/data/obsm/<path:obsm_key>", {"obsm_key": "X_umap"}, {}),
    ("GET", "/api/v1/data/varm/<path:varm_key>", {"varm_key": "PCs"}, {}),
    ("GET", "/api/v1/data/obsp/<path:obsp_key>", {"obsp_key": "conn"}, {"rows": "0"}),
    ("GET", "/api/v1/data/varp/<path:varp_key>", {"varp_key": "corr"}, {"rows": "0"}),
    ("GET", "/api/v1/data/uns/<path:uns_key>", {"uns_key": "title"}, {}),
    ("GET", "/api/v1/data/paginated", {}, {"matrix_type": "X"}),
    ("GET", "/api/v1/data/genes", {}, {}),
    ("GET", "/api/v1/data/cells", {}, {}),
    ("GET", "/api/v1/data/names", {}, {"axis": "var"}),
    ("GET", "/api/v1/data/names/duplicates", {}, {"axis": "var"}),
    ("GET", "/api/v1/data/subset", {}, {"column": "cell_type", "value": "x"}),
    ("GET", "/api/v1/data/subset/locate", {}, {"rows": "0"}),
    ("GET", "/api/v1/data/statistics", {}, {}),
    ("GET", "/api/v1/data/obsm_dataframe_columns", {}, {"key": "X_umap"}),
    ("GET", "/api/v1/data/varm_dataframe_columns", {}, {"key": "PCs"}),
    ("GET", "/api/v1/data/by_path", {}, {"path": "X", "rows": "0"}),
    ("GET", "/api/v1/data/matrix_kind", {}, {}),
    ("POST", "/api/v1/data/cell_groups", {}, {"shape": "grid", "mode": "1d", "partitionings": [{"source": {"type": "obs", "key": "cell_type"}}]}),
    ("POST", "/api/v1/data/gene_score", {}, {"recipe": {"genes": ["G0"]}}),
    ("POST", "/api/v1/data/refresh", {}, {}),
    ("GET", "/api/v1/datasets/details", {}, {}),
    ("GET", "/api/v1/datasets/info", {}, {}),
    ("GET", "/api/v1/datasets/<path:dataset_path>", {}, {}),
    ("GET", "/api/v1/datasets/<path:dataset_path>/info", {}, {}),
    ("GET", "/api/v1/datasets/<path:dataset_path>/uns/structure", {}, {}),
    ("GET", "/api/v1/datasets/<path:dataset_path>/uns/<path:uns_key>", {"uns_key": "title"}, {}),
    ("GET", "/api/v1/datasets/uns/<path:uns_key>", {"uns_key": "title"}, {}),
    ("GET", "/api/v1/zarr/to_anndata", {}, {}),
    ("GET", "/api/v1/zarr/url", {}, {}),
    ("GET", "/api/v1/dataset/panel-sets", {}, {}),
    ("GET", "/api/v1/dataset/panel-sets/load", {}, {"name": "x"}),
    ("GET", "/api/v1/dataset/panel-sets/write-check", {}, {}),
]
#: routes under the same prefixes that do not read a named dataset's content (they list, or name no dataset, or write)
OTHERS = {
    "/api/v1/data/names/status", "/api/v1/datasets", "/api/v1/datasets/search", "/api/v1/datasets/folder",
    "/api/v1/datasets/lookup", "/api/v1/dataset/panel-sets/save", "/api/v1/dataset/panel-sets/delete",
    "/api/v1/dataset/panel-sets/default", "/api/v1/dataset/write-flag", "/api/v1/dataset/write-flag/clear",
    "/api/v1/dataset/write-flag/restore", "/api/v1/datasets/text-search",
}
#: routes of the reads above that answer without reading the dataset (an URL, a budget, a method they do not have for a zarr store):
#: for these only the marker and library text are asserted
NEED_NOT_REFUSE = {
    "/api/v1/zarr/url", "/api/v1/data/matrix_kind", "/api/v1/data/fingerprint",
}


def test_every_read_route_is_in_the_list(tmp_path, monkeypatch):
    app = World(tmp_path, monkeypatch, False, False).app
    listed = {rule for _, rule, _, _ in READS} | OTHERS
    found = {r.rule for r in app.url_map.iter_rules()
             if re.match(r"/api/v1/(data|datasets|dataset|zarr)(/|$)", r.rule)}
    assert found - listed == set() and {r for _, r, _, _ in READS} - found == set()


def _call(world, method, rule, values, query, dataset):
    path, query = rule, dict(query)
    if "<path:dataset_path>" in rule:
        path = path.replace("<path:dataset_path>", os.path.relpath(dataset, world.data))
    for name, value in values.items():
        path = path.replace(f"<path:{name}>", value)
    if "<path:dataset_path>" not in rule:
        query["path" if rule in ("/api/v1/datasets/info", "/api/v1/datasets/details") else "dataset_path"] = dataset
    if method == "GET":
        return world.client.get(path, query_string=query)
    from annzarro.tests.server.admin_helpers import unsafe_headers
    named = {"dataset_path": query.pop("dataset_path")}
    if world.auth:
        return world.client.post(path, query_string=named, data=json.dumps(query), headers=unsafe_headers(world.client))
    return world.client.post(path, query_string=named, json=query)


_AGENT_SETTINGS = [(False, False), (False, True), (True, False), (True, True)]
_AGENT_IDS = [f"signin-{'on' if a else 'off'}-agents-{'on' if g else 'off'}" for a, g in _AGENT_SETTINGS]


@pytest.fixture(params=_AGENT_SETTINGS, ids=_AGENT_IDS)
def world(request, tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch, *request.param)


def _read_all(world, dataset):
    out = {}
    for method, rule, values, query in READS:
        response = _call(world, method, rule, values, query, dataset)
        _no_trace(response, rule)
        _no_own_path(response, world, rule)
        out[rule] = _answer(response, world)
    return out


def _confined_answers(tmp_path, monkeypatch, auth=False, agents=False):
    twin = _twin(tmp_path, monkeypatch, auth, agents)
    answers = _read_all(twin, _root_linked(twin, None))
    status, text = answers["/api/v1/data/fingerprint"]
    # with sign-in the server is hosted and refuses a root that links out before any reader does
    assert status == 403 and (OUTSIDE in text or auth and "outside_data_dir" in text), text
    return answers


@pytest.mark.parametrize("auth,agents", _AGENT_SETTINGS, ids=_AGENT_IDS)
def test_a_dataset_whose_root_is_a_link_into_the_state_folder_is_refused_by_every_read_route(tmp_path, monkeypatch, auth, agents):
    confined = _confined_answers(tmp_path, monkeypatch, auth, agents)
    world = World(tmp_path, monkeypatch, auth, agents)
    dataset = _root_linked(world, "state")
    before = _log_count(world)
    own = _read_all(world, dataset)
    for rule, answer in own.items():
        _as_confined(answer, confined[rule], rule)
    assert _log_count(world) == before
    log = world.log.read_text(encoding="utf-8")
    assert auth or "leads into AnnZarro's own files" in log
    assert "linked.zarr" in log


@pytest.mark.parametrize("kind", [k for k in FOLDERS if k != "state"])
def test_a_dataset_whose_root_is_a_link_into_an_own_folder_is_refused(tmp_path, monkeypatch, kind):
    confined = _confined_answers(tmp_path, monkeypatch, agents=True)
    world = World(tmp_path, monkeypatch, False, True)
    for rule, answer in _read_all(world, _root_linked(world, kind)).items():
        _as_confined(answer, confined[rule], rule)


CHUNK_READS = [("/api/v1/data/uns/leak", True, {}), ("/api/v1/datasets/uns/leak", True, {}),
               ("/api/v1/datasets/evil.zarr/uns/leak", False, {}), ("/api/v1/data/by_path", True, {"path": "uns/leak"})]


def _read_chunk(world, store):
    out = []
    for url, named, query in CHUNK_READS:
        response = world.client.get(url, query_string={**({"dataset_path": store} if named else {}), **query})
        _no_trace(response, url)
        out.append(_answer(response, world))
    return out


@pytest.mark.parametrize("kind", FOLDERS + FILES)
@pytest.mark.parametrize("auth,agents", _AGENT_SETTINGS, ids=_AGENT_IDS)
def test_a_chunk_linked_to_an_own_file_is_refused(tmp_path, monkeypatch, auth, agents, kind):
    world = World(tmp_path, monkeypatch, auth, agents)
    store = _chunk_linked(world, world.target(kind))
    before = _log_count(world)
    own = _read_chunk(world, store)
    assert _log_count(world) == before
    assert own[0][0] >= 400 and own[2][0] >= 400, own
    if kind != "run" or (auth, agents) != (False, False):
        return                  # the twin is one per setting of sign-in and agents: compared once, below
    twin = _twin(tmp_path, monkeypatch)
    donor = twin.tmp / "donor.bin"
    donor.write_bytes(b"x" * 64)
    for url, a, b in zip(CHUNK_READS, own, _read_chunk(twin, _chunk_linked(twin, donor))):
        assert a[0] == b[0], (url, a, b)


def _element_links(store):
    """``(element the chunk or file belongs to, its file, the route that reads it, query)`` for the slots of a dataset."""
    root = zarr_compat.open_group(store, mode="r")
    index = root["var"].attrs.get("_index", "_index")
    return [("X", "/api/v1/data/X", {"gene": "0"}), ("layers/counts", "/api/v1/data/layer/counts", {"gene": "0"}),
            (f"var/{index}", "/api/v1/data/genes", {}), ("obsm/X_umap", "/api/v1/data/obsm/X_umap", {}),
            ("obsp/conn", "/api/v1/data/obsp/conn", {"rows": "0"}), ("uns/vec", "/api/v1/data/uns/vec", {})]


def _link_slot(store, slot, target):
    """Every chunk of the slot's element becomes a link to ``target``; the route that reads it and its query."""
    element, url, query = _element_links(store)[slot]
    for folder, _, files in os.walk(os.path.join(store, *element.split("/"))):
        for name in files:
            if name not in METADATA:
                _relink(os.path.join(folder, name), target)
    return url, query


@pytest.mark.parametrize("slot", range(6), ids=["X", "layer", "names", "obsm", "obsp", "uns"])
def test_every_slot_with_a_chunk_linked_to_an_own_file_is_refused(tmp_path, monkeypatch, slot):
    def read(world, target):
        store = make_rich_store(world.data / "evil.zarr", zarr2=True)
        url, query = _link_slot(store, slot, target)
        response = world.client.get(url, query_string={"dataset_path": store, **query})
        _no_trace(response, url)
        return _answer(response, world)

    twin = _twin(tmp_path, monkeypatch)
    donor = twin.tmp / "donor.bin"
    donor.write_bytes(b"x" * 64)
    confined = read(twin, donor)
    world = World(tmp_path, monkeypatch, False, False)
    own = read(world, world.target("run"))
    assert own[0] >= 400, own
    _as_confined(own, confined, slot)
    assert "leads into AnnZarro's own files" in world.log.read_text(encoding="utf-8")


def _document(store, element):
    """The metadata files of ``element`` (the attributes: ``.zattrs``, or ``zarr.json`` of format 3)."""
    directory = os.path.join(store, *element.split("/")) if element else store
    return [os.path.join(directory, n) for n in (".zattrs", ".zarray", ".zgroup", "zarr.json") if os.path.exists(os.path.join(directory, n))]


@pytest.mark.parametrize("kind", ["run", "users", "cache", "named-config"])
@pytest.mark.parametrize("element", ["", "uns/vec", "obs"], ids=["root", "array", "group"])
def test_a_metadata_file_linked_to_an_own_file_is_refused(tmp_path, monkeypatch, kind, element):
    url = {"": "/api/v1/data/info", "uns/vec": "/api/v1/data/uns/vec", "obs": "/api/v1/data/obs"}[element]

    def read(world, target):
        store = make_rich_store(world.data / "evil.zarr", zarr2=True)
        if os.path.exists(os.path.join(store, ".zmetadata")):
            os.remove(os.path.join(store, ".zmetadata"))
        for name in _document(store, element):
            _relink(name, target)
        out = []
        for route, query in ((url, {"dataset_path": store}), ("/api/v1/datasets/info", {"path": store})):
            response = world.client.get(route, query_string=query)
            _no_trace(response, route)
            out.append(_answer(response, world))
        return out

    twin = _twin(tmp_path, monkeypatch)
    donor = twin.tmp / "donor.json"
    donor.write_text('{"zarr_format": 2}', encoding="utf-8")
    confined = read(twin, donor)
    world = World(tmp_path, monkeypatch, False, False)
    target = world.target(kind)
    before = _log_count(world)
    own = read(world, target)
    for route, a, b in zip((url, "info"), own, confined):
        _as_confined(a, b, route)
    assert _log_count(world) == before


def test_the_consolidated_listing_linked_to_an_own_file_is_refused(tmp_path, monkeypatch):
    def read(world, target):
        store = make_rich_store(world.data / "evil.zarr", zarr2=True)
        listing = next(os.path.join(store, n) for n in (".zmetadata", "zarr.json") if os.path.exists(os.path.join(store, n)))
        _relink(listing, target)
        response = world.client.get("/api/v1/data/info", query_string={"dataset_path": store})
        _no_trace(response, "info")
        return _answer(response, world)

    twin = _twin(tmp_path, monkeypatch)
    donor = twin.tmp / "donor.json"
    donor.write_text('{"zarr_format": 2}', encoding="utf-8")
    confined = read(twin, donor)
    world = World(tmp_path, monkeypatch, False, False)
    own = read(world, world.target("run"))
    # as the confined read: an error where the listing is the root's own document (zarr 3); where it is only an index
    # beside the metadata files (zarr 2) the dataset is read from those files
    _as_confined(own, confined, "info")
    assert "leads into AnnZarro's own files" in world.log.read_text(encoding="utf-8")


# -- nothing is opened on the way, and the listings show nothing ----------------------------------------------------------

_opened = []
_watching = []


def _audit(event, args):
    if _watching and event == "open" and isinstance(args[0], str):
        data, own = _watching[-1]
        path = os.path.abspath(args[0])
        if path.startswith(data + os.sep) and any(os.path.realpath(path).startswith(o + os.sep) for o in own):
            _opened.append(path)


sys.addaudithook(_audit)


def test_no_own_file_is_opened_through_a_dataset_path(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, False, True)
    dataset = _root_linked(world, "state")
    chunk = _chunk_linked(world, world.target("run"))
    _watching.append((str(world.data), [os.path.realpath(world.state), os.path.realpath(world.cache)]))
    del _opened[:]
    try:
        for method, rule, values, query in READS:
            _call(world, method, rule, values, query, dataset)
        world.client.get("/api/v1/data/uns/leak", query_string={"dataset_path": chunk})
        for url in ("/api/v1/datasets", "/api/v1/datasets/folder", "/api/v1/core/datasets"):
            _no_trace(world.client.get(url), url)
        _no_trace(world.client.get("/api/v1/datasets/search", query_string={"q": MARKER}), "search")
        _no_trace(world.client.get("/api/v1/directories/list", query_string={"path": dataset}), "directories")
    finally:
        _watching.pop()
    assert _opened == []


@pytest.mark.parametrize("kind", ["state", "cache"])
def test_an_own_folder_is_not_listed_through_a_link(tmp_path, monkeypatch, kind):
    world = World(tmp_path, monkeypatch, False, False)
    planted = _planted(os.path.dirname(world.target(kind)))
    (world.data / "folder").mkdir()
    os.symlink(os.path.dirname(planted), world.data / "folder" / "inside")
    for url, query in [("/api/v1/datasets/folder", {"folder": "folder/inside"}),
                       ("/api/v1/directories/list", {"path": str(world.data / "folder" / "inside")})]:
        response = world.client.get(url, query_string=query)
        assert "planted" not in response.get_data(as_text=True), (url, response.get_data(as_text=True)[:300])
        _no_trace(response, url)


def test_the_description_search_does_not_read_an_own_file(tmp_path, monkeypatch):
    from annzarro.server import text_index
    world = World(tmp_path, monkeypatch, False, False)
    store = make_rich_store(world.data / "evil.zarr", zarr2=True)
    _plain(world.data / "fine.zarr")
    # the README is a text the crawl reads: its chunk is a link to an own file
    root = zarr_compat.open_group(store, mode="a")
    readme = zarr_compat.new_array(root["uns"], "README", shape=(), dtype=str)
    readme[()] = "plain words"
    readme.attrs.update({"encoding-type": "string", "encoding-version": "0.2.0"})
    zarr_compat.consolidate(store)
    for folder, _, files in os.walk(os.path.join(store, "uns", "README")):
        for name in files:
            if name not in METADATA:
                _relink(os.path.join(folder, name), world.target("run"))
    with world.app.app_context():
        text_index.crawl(world.app.config)
    kept = text_index.load(world.app.config)
    assert kept is not None and len(kept) == 2, "the crawl reached both datasets"
    assert MARKER not in json.dumps(kept.entries)
    assert "leads into AnnZarro's own files" in world.log.read_text(encoding="utf-8")
    response = world.client.get("/api/v1/datasets/text-search", query_string={"q": MARKER})
    assert response.get_json()["results"] == [], response.get_data()[:400]


# -- the agent tools that read a dataset ---------------------------------------------------------------------------------

PANEL_SET = {"name": "t", "view": {"v": 1, "layout": {"v": 1, "hierarchy": [{"type": "tile", "id": "cell-plot-a"}],
                                                      "controlState": {}, "panelConfigs": {"cell-plot-a": {"id": "cell-plot-a"}}}}}


def _tool(world, token, name, **arguments):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    return world.app.test_client().post("/mcp", json=body, headers={"Authorization": f"Bearer {token}"})


CALLS = [("describe_dataset", {"stats": True}), ("list_panel_sets", {}), ("check_panel_set", {"set": PANEL_SET}),
         ("check_panel_set", {}), ("render", {"set": PANEL_SET})]


def _call_tools(world, name_of_dataset):
    token, _ = make_token(world.app, user="alice" if world.auth else None, datasets=[name_of_dataset])
    out = []
    for name, arguments in CALLS:
        reply = _tool(world, token, name, dataset=name_of_dataset, **arguments)
        _no_trace(reply, name)
        result = reply.get_json()["result"]
        text = json.dumps(result["structuredContent"], sort_keys=True).replace(str(world.tmp), "TMP")
        out.append((result["isError"], re.sub(r'"(render|id|expires|created)": "[^"]*"', r'"\1": 0', text)))
    return out


@pytest.mark.parametrize("auth", [False, True], ids=["signin-off", "signin-on"])
def test_every_agent_tool_that_reads_a_dataset_is_refused(tmp_path, monkeypatch, auth):
    twin = _twin(tmp_path, monkeypatch, auth, True)
    _root_linked(twin, None)
    confined = _call_tools(twin, "linked.zarr")
    limits.reset()
    world = World(tmp_path, monkeypatch, auth, True)
    _root_linked(world, "state")
    before = _log_count(world)
    own = _call_tools(world, "linked.zarr")
    for (name, _), a, b in zip(CALLS, own, confined):
        assert a == (b[0], b[1].replace(OUTSIDE, OWN)), (name, a, b)
    assert own[0][0], own[0]
    assert _log_count(world) == before


# -- .h5ad ----------------------------------------------------------------------------------------------------------------

H5_ROUTES = [("/api/v1/data/info", "dataset_path", {}), ("/api/v1/data/dataset_structure", "dataset_path", {}),
             ("/api/v1/data/X", "dataset_path", {"gene": "0"}), ("/api/v1/data/obs", "dataset_path", {}),
             ("/api/v1/datasets/details", "path", {}), ("/api/v1/dataset/panel-sets", "dataset_path", {})]


def _h5ad(path):
    from annzarro.tests.server.test_h5ad_sparse_x import _write
    _write(path, "dense")


def _own_h5(path):
    import h5py
    with h5py.File(path, "w") as fh:
        fh["s"] = np.frombuffer((MARKER * 8).encode(), dtype=np.uint8)


def _h5_link_kinds(world, holder):
    """``{name: path of an .h5ad in the data folder that leads into ``holder``}``."""
    import h5py
    holder.mkdir(exist_ok=True)
    secret = holder / "kept.h5"
    _own_h5(secret)
    run = holder / "raw.bin"
    run.write_text(MARKER * 4, encoding="utf-8")
    data = world.data
    made = {}
    _h5ad(data / "external-link.h5ad")
    with h5py.File(data / "external-link.h5ad", "a") as fh:
        fh["uns_link"] = h5py.ExternalLink(str(secret), "/s")
    made["external-link"] = data / "external-link.h5ad"
    _h5ad(data / "external-storage.h5ad")
    with h5py.File(data / "external-storage.h5ad", "a") as fh:
        fh.create_dataset("stored", shape=(os.path.getsize(run),), dtype=np.uint8,
                          external=[(str(run), 0, os.path.getsize(run))])
    made["external-storage"] = data / "external-storage.h5ad"
    with h5py.File(data / "hop.h5", "w") as fh:
        fh["x"] = h5py.ExternalLink(str(secret), "/s")
    _h5ad(data / "hop.h5ad")
    with h5py.File(data / "hop.h5ad", "a") as fh:
        fh["hop"] = h5py.ExternalLink("hop.h5", "/")
    made["hop"] = data / "hop.h5ad"
    _h5ad(data / "virtual.h5ad")
    with h5py.File(data / "virtual.h5ad", "a") as fh:
        layout = h5py.VirtualLayout(shape=(len(MARKER) * 8,), dtype=np.uint8)
        layout[:] = h5py.VirtualSource(str(secret), "s", shape=(len(MARKER) * 8,))
        fh.create_virtual_dataset("virtual", layout)
    made["virtual"] = data / "virtual.h5ad"
    _h5ad(holder / "planted.h5ad")
    os.symlink(holder / "planted.h5ad", data / "linked.h5ad")
    made["linked-file"] = data / "linked.h5ad"
    return made


def _read_h5ad(world, path):
    out = []
    for url, name, query in H5_ROUTES:
        response = world.client.get(url, query_string={name: path, **query})
        _no_trace(response, url)
        out.append(_answer(response, world))
    return out


@pytest.mark.parametrize("kind", ["external-link", "external-storage", "hop", "virtual", "linked-file"])
@pytest.mark.parametrize("follow", [True, False], ids=["links-followed", "links-confined"])
def test_an_h5ad_that_leads_into_an_own_folder_is_refused(tmp_path, monkeypatch, kind, follow):
    twin = _twin(tmp_path, monkeypatch)
    confined = _read_h5ad(twin, str(_h5_link_kinds(twin, twin.tmp / "outside")[kind]))
    world = World(tmp_path, monkeypatch, False, False, follow_symlinks_outside=follow)
    own = _read_h5ad(world, str(_h5_link_kinds(world, world.state / "kept")[kind]))
    for (url, _, _), a, b in zip(H5_ROUTES, own, confined):
        _as_confined(a, b, url)
    assert own[0][0] >= 400, own[0]
    assert "leads into AnnZarro's own files" in world.log.read_text(encoding="utf-8")


def test_an_h5ad_with_a_link_to_another_file_opens_as_before(tmp_path, monkeypatch):
    import h5py
    world = World(tmp_path, monkeypatch, False, False)
    (tmp_path / "outside").mkdir()
    _own_h5(tmp_path / "outside" / "other.h5")
    path = world.data / "a.h5ad"
    _h5ad(path)
    with h5py.File(path, "a") as fh:
        fh["elsewhere"] = h5py.ExternalLink(str(tmp_path / "outside" / "other.h5"), "/s")
    for url, name, query in H5_ROUTES[:4]:
        response = world.client.get(url, query_string={name: str(path), **query})
        assert response.status_code == 200, (url, response.get_data(as_text=True)[:300])


# -- and nothing else changes --------------------------------------------------------------------------------------------

def _plain(path, value=7):
    store = make_rich_store(path, zarr2=True)
    root = zarr_compat.open_group(store, mode="a")
    zarr_compat.write_array(root["uns"], "real", np.full(4, value, dtype=np.int32))
    zarr_compat.consolidate(store)
    return store


def _read(world, store, key="real"):
    return world.client.get(f"/api/v1/data/uns/{key}", query_string={"dataset_path": str(store)})


@pytest.mark.parametrize("follow", [True, False], ids=["links-followed", "links-confined"])
def test_links_to_other_places_open_as_before(tmp_path, monkeypatch, follow):
    world = World(tmp_path, monkeypatch, False, True, follow_symlinks_outside=follow)
    donor = _plain(tmp_path / "outside" / "donor.zarr", value=9)
    os.symlink(donor, world.data / "linked.zarr")
    store = _plain(world.data / "here.zarr")
    chunk = _chunk_of(os.path.join(store, "uns", "real"))
    _relink(chunk, _chunk_of(os.path.join(donor, "uns", "real")))
    for dataset in (world.data / "linked.zarr", store):
        response = _read(world, dataset)
        if follow:
            assert response.status_code == 200 and response.get_json()["data"] == [9] * 4, response.get_data()[:300]
        else:
            assert response.status_code >= 400 and "data" not in response.get_json(), response.get_data()[:300]


@pytest.mark.parametrize("follow", [True, False], ids=["links-followed", "links-confined"])
def test_a_data_folder_inside_the_state_folder_serves_its_datasets(tmp_path, monkeypatch, follow):
    data = state_dir_of(tmp_path) / "shared" / "data"
    data.mkdir(parents=True)
    world = World(tmp_path, monkeypatch, False, False, data_dir=str(data), follow_symlinks_outside=follow)
    assert world.log.read_text(encoding="utf-8").count("lies inside AnnZarro's own folder") == 1
    store = _plain(data / "here.zarr")
    response = _read(world, store)
    assert response.status_code == 200 and response.get_json()["data"] == [7] * 4, response.get_data()[:300]
    listed = world.client.get("/api/v1/datasets").get_data(as_text=True)
    assert "here.zarr" in listed
    other = _plain(data / "there.zarr")                  # not read before: the reader keeps what it has read
    _relink(_chunk_of(os.path.join(other, "uns", "real")), world.target("run"))
    refused = _read(world, other)
    _no_trace(refused, "a link back into the state folder")
    assert refused.status_code >= 400 and "data" not in refused.get_json(), refused.get_data()[:300]


def test_a_folder_that_only_starts_like_an_own_folder_is_not_own(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, False, False)
    donor = _plain(tmp_path / (world.state.name + "-old") / "donor.zarr", value=9)
    os.symlink(donor, world.data / "linked.zarr")
    response = _read(world, world.data / "linked.zarr")
    assert response.status_code == 200 and response.get_json()["data"] == [9] * 4, response.get_data()[:300]


def test_a_configuration_file_read_at_start_is_named_as_own(tmp_path, monkeypatch):
    from annzarro.utils.config_manager import ConfigManager
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    named = tmp_path / "site.yaml"
    named.write_text("server:\n  port: 8123\n", encoding="utf-8")
    manager = ConfigManager()
    manager.load_config(config_path=str(named))
    assert str(named) in manager.to_flask_config().get("config_files", [])


@pytest.mark.parametrize("level", ["uns", "uns/annzarro", "uns/annzarro/panel_sets"])
def test_the_documents_of_saved_panel_sets_linked_to_an_own_file_are_refused(tmp_path, monkeypatch, level):
    from annzarro.core import dataset_panel_sets as ps
    world = World(tmp_path, monkeypatch, False, False)
    store = make_rich_store(world.data / "evil.zarr", zarr2=True)
    ps.save_set(store, "Mine", PANEL_SET, default=True)
    for name in _document(store, level):
        _relink(name, world.target("panel-sets"))
    _watching.append((str(world.data), [os.path.realpath(world.state)]))
    del _opened[:]
    try:
        for url, query in [("/api/v1/dataset/panel-sets", {}), ("/api/v1/dataset/panel-sets/load", {"name": "Mine"}),
                           ("/api/v1/dataset/panel-sets/write-check", {})]:
            _no_trace(world.client.get(url, query_string={"dataset_path": store, **query}), url)
    finally:
        _watching.pop()
    assert _opened == []


def test_the_details_of_a_link_to_an_own_file_give_no_size(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, False, False)
    os.symlink(world.target("users"), world.data / "x.h5ad")
    details = world.client.get("/api/v1/datasets/details", query_string={"path": str(world.data / "x.h5ad")})
    _no_trace(details, "details")
    assert details.get_json().get("size_bytes") is None, details.get_data()[:400]


@pytest.mark.parametrize("level", ["directory", "root"])
def test_a_directory_swapped_for_a_link_is_seen_at_once(tmp_path, monkeypatch, level):
    from annzarro.core import store_confine
    world = World(tmp_path, monkeypatch, False, False)
    store = world.data / "e.zarr"
    (store / "a").mkdir(parents=True)
    (store / "a" / "secret").write_bytes(b"data")
    name = os.path.basename(world.target("run"))
    (store / "a" / name).write_bytes(b"data")
    confine = store_confine.Confinement(store)
    confine.check("a/" + name)
    swapped = store / "a" if level == "directory" else store
    os.rename(swapped, str(swapped) + ".was")
    if level == "root":
        holder = world.state / "elsewhere"
        holder.mkdir()
        os.symlink(os.path.dirname(world.target("run")), holder / "a")
        os.symlink(holder, swapped)
    else:
        os.symlink(os.path.dirname(world.target("run")), swapped)
    with pytest.raises(store_confine.StoreEscapeError):
        confine.check("a/" + name)


@pytest.mark.parametrize("arrangement", ["data-is-state", "panel-sets-is-data", "under-legacy-sessions"])
def test_datasets_in_a_data_folder_shared_with_own_files_are_served_and_the_own_files_are_not(tmp_path, monkeypatch,
                                                                                             arrangement):
    data, config = tmp_path / "shared", {}
    data.mkdir()
    if arrangement == "data-is-state":
        config = {"state_dir": str(data)}
    elif arrangement == "panel-sets-is-data":
        config = {"panel_sets_dir": str(data)}
    folder = data
    if arrangement == "under-legacy-sessions":
        folder = data / "sessions"
        folder.mkdir()
        (folder / "kept.json").write_text("{}", encoding="utf-8")
    world = World(tmp_path, monkeypatch, False, False, data_dir=str(data), **config)
    store = _plain(folder / "here.zarr")
    served = _read(world, store)
    assert served.status_code == 200, served.get_data()[:400]
    if arrangement == "data-is-state":
        (data / "run").mkdir(exist_ok=True)
        own = str(data / "run" / "server-1.json")          # the run folder of this state folder
    else:
        own = str(folder / "mine.json")                    # a saved panel set
    with open(own, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"note": MARKER}))
    other = _plain(folder / "there.zarr")
    _relink(_chunk_of(os.path.join(other, "uns", "real")), own)
    refused = _read(world, other)
    assert refused.status_code >= 400, refused.get_data()[:400]
    _no_trace(refused, arrangement)


# -- a root link, a module-scoped app, listings, details, the cost of a read, an .h5ad linked to many files, admin roots -------

def _own_of(state, files=()):
    return lambda: ([str(state)], [str(f) for f in files], [])


def test_a_root_link_whose_target_folder_is_swapped_is_seen_at_once(tmp_path):
    """data/ds.zarr is a link to outside/a/ds; a writer of outside/ swaps ``a`` for a link into the state folder."""
    data, state, outside = tmp_path / "data", tmp_path / "state", tmp_path / "outside"
    (outside / "a" / "ds").mkdir(parents=True)
    (outside / "a" / "ds" / "k").write_bytes(b"data")
    (state / "ds").mkdir(parents=True)
    (state / "ds" / "k").write_bytes(MARKER.encode())
    data.mkdir()
    os.symlink(outside / "a" / "ds", data / "ds.zarr")
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    confine = store_confine.Confinement(str(data / "ds.zarr"))
    confine.check("k")
    os.rename(outside / "a", outside / "a.was")
    os.symlink(state, outside / "a")
    with pytest.raises(store_confine.StoreEscapeError):
        confine.check("k")


@pytest.fixture(scope="module")
def module_app(tmp_path_factory):
    base = tmp_path_factory.mktemp("modapp")
    (base / "data").mkdir()
    return make_app(base)


def test_a_module_scoped_app_reads_with_the_own_files_checks(module_app):
    """A server always keeps its own files out; a test module that builds its app once reads as that server reads."""
    assert store_confine._own_fn is not None


def test_every_folder_the_server_owns_is_left_out_of_a_listing_of_the_folder_it_lies_in(tmp_path, monkeypatch):
    from annzarro.server import panel_sets
    (tmp_path / "data").mkdir()
    users = tmp_path / "data" / "users.json"
    users.write_text("{}", encoding="utf-8")
    world = World(tmp_path, monkeypatch, False, False, user_file=str(users))
    (world.data / "annzarro_admin").mkdir(exist_ok=True)
    _plain(world.data / "annzarro_admin" / "p.zarr")
    _plain(world.data / "okfolder" / "q.zarr")
    names = panel_sets.state_folders_in(world.app.config, str(world.data))
    assert "annzarro_admin" in names and "okfolder" not in names, names
    for url, query in [("/api/v1/datasets/folder", {}), ("/api/v1/directories/list", {"path": str(world.data)})]:
        text = world.client.get(url, query_string=query).get_data(as_text=True)
        assert "okfolder" in text, (url, text[:300])
        assert "annzarro_admin" not in text, (url, text[:600])


def test_naming_the_folders_the_server_owns_costs_the_same_on_every_listing(tmp_path, monkeypatch):
    from annzarro.server import panel_sets
    world = World(tmp_path, monkeypatch, False, False)
    for i in range(3):
        (world.data / f"f{i}").mkdir()
    panel_sets.state_folders_in(world.app.config, str(world.data))
    calls = []
    real = os.lstat

    def counting(path, *a, **k):
        calls.append(str(path))
        return real(path, *a, **k)
    import unittest.mock as mock
    with mock.patch("os.lstat", counting):
        for _ in range(10):
            panel_sets.state_folders_in(world.app.config, str(world.data))
    assert len(calls) / 10 <= 8, (len(calls) / 10, calls[:12])


def test_a_server_whose_own_folders_cannot_be_named_says_so_once(tmp_path, monkeypatch):
    import logging
    from annzarro.server import confinement, panel_sets
    world = World(tmp_path, monkeypatch, False, False)
    monkeypatch.setattr(confinement, "own_places", lambda config: 1 / 0)
    records = []
    handler = logging.Handler(level=logging.WARNING)
    handler.emit = records.append
    log = logging.getLogger("annzarro.server.panel_sets")
    log.addHandler(handler)
    try:
        for _ in range(4):
            panel_sets.state_folders_in(world.app.config, str(world.data))
    finally:
        log.removeHandler(handler)
    assert len(records) == 1, [r.getMessage() for r in records]


def test_an_admin_folder_added_earlier_inside_an_own_folder_is_named_at_start(tmp_path, monkeypatch):
    import logging
    from annzarro.server import confinement
    from annzarro.server.admin import overlay
    world = World(tmp_path, monkeypatch, False, False, admin_data_roots=[str(tmp_path)])
    inner = world.state / "inner"
    inner.mkdir()

    def add(data):
        data.setdefault("data_roots", []).append({"path": str(inner), "added_by": "root", "added_at": "2026-01-01T00:00:00+00:00"})
    overlay.update(world.app.config, add)
    records = []
    handler = logging.Handler(level=logging.WARNING)
    handler.emit = records.append
    log = logging.getLogger("annzarro.server.confinement")
    log.addHandler(handler)
    try:
        confinement.note_data_in_own_folders(world.app.config)
    finally:
        log.removeHandler(handler)
    assert any(str(inner) in r.getMessage() for r in records), [r.getMessage() for r in records]


def test_the_details_of_a_deeper_link_into_an_own_folder_give_no_time(tmp_path, monkeypatch):
    world = World(tmp_path, monkeypatch, False, False)
    os.symlink(world.state, world.data / "lnk")
    (world.state / "run" / "x.json").write_text(MARKER, encoding="utf-8")
    response = world.client.get("/api/v1/datasets/details", query_string={"path": str(world.data / "lnk" / "run" / "x.json")})
    assert response.status_code != 200 or response.get_json().get("modified") is None, response.get_data()[:300]
    _no_trace(response, "details")


def test_a_key_read_costs_a_bounded_number_of_lstat_calls(tmp_path):
    data, state = tmp_path / "data", tmp_path / "state"
    deep = data / "ds.zarr" / "a" / "b" / "c"
    deep.mkdir(parents=True)
    state.mkdir()
    (deep / "0").write_bytes(b"x")
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    confine = store_confine.Confinement(str(data / "ds.zarr"))
    confine.check("a/b/c/0")
    calls = []
    real = os.lstat

    def counting(path, *a, **k):
        calls.append(str(path))
        return real(path, *a, **k)
    import unittest.mock as mock
    with mock.patch("os.lstat", counting):
        for _ in range(5):
            confine.check("a/b/c/0")
    per_key = len(calls) / 5
    assert per_key <= 4 + 2, calls[:12]                  # one for each component, and at most two for the root
    assert store_confine._dirs == {}, "with own folders to keep, no directory is remembered as safe"


def test_an_h5ad_that_links_to_many_files_opens_and_the_one_that_is_an_own_file_does_not(tmp_path, monkeypatch):
    import h5py
    world = World(tmp_path, monkeypatch, False, False)
    (tmp_path / "outside").mkdir()
    for i in range(70):
        _own_h5(tmp_path / "outside" / f"o{i}.h5")
    path = world.data / "many.h5ad"
    _h5ad(path)
    with h5py.File(path, "a") as fh:
        for i in range(70):
            fh[f"l{i}"] = h5py.ExternalLink(str(tmp_path / "outside" / f"o{i}.h5"), "/s")
    ok = world.client.get("/api/v1/data/info", query_string={"dataset_path": str(path)})
    assert ok.status_code == 200, ok.get_data(as_text=True)[:300]
    secret = world.state / "kept.h5"
    _own_h5(secret)
    with h5py.File(path, "a") as fh:
        fh["l_own"] = h5py.ExternalLink(str(secret), "/s")
    refused = world.client.get("/api/v1/data/info", query_string={"dataset_path": str(path)})
    assert refused.status_code >= 400
    _no_trace(refused, "many")


def test_get_partial_values_checks_each_key_once(tmp_path):
    zarr = pytest.importorskip("zarr")
    if int(zarr.__version__.split(".")[0]) < 3:
        pytest.skip("zarr 3 store")
    import asyncio
    data, state = tmp_path / "data", tmp_path / "state"
    (data / "ds.zarr").mkdir(parents=True)
    state.mkdir()
    (data / "ds.zarr" / "shard").write_bytes(b"x" * 100)
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    store = store_confine.local_store(data / "ds.zarr")
    seen = []
    real = store._confine.check
    store._confine.check = lambda key: (seen.append(key), real(key))[1]
    from zarr.abc.store import RangeByteRequest
    from zarr.core.buffer import default_buffer_prototype
    ranges = [("shard", RangeByteRequest(i, i + 4)) for i in range(0, 40, 4)]
    asyncio.run(store.get_partial_values(default_buffer_prototype(), ranges))
    assert seen.count("shard") == 1, seen


def test_a_store_lists_checks_existence_and_size_through_the_same_rule(tmp_path):
    zarr = pytest.importorskip("zarr")
    import asyncio
    data, state = tmp_path / "data", tmp_path / "state"
    (data / "ds.zarr" / "ok").mkdir(parents=True)
    (data / "ds.zarr" / "ok" / "k").write_bytes(b"x")
    state.mkdir()
    (state / "f").write_bytes(MARKER.encode())
    os.symlink(state, data / "ds.zarr" / "own")
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    store = store_confine.local_store(data / "ds.zarr")
    refused = store_confine.StoreEscapeError
    if int(zarr.__version__.split(".")[0]) >= 3:
        async def run():
            with pytest.raises(refused):
                [k async for k in store.list_dir("own")]
            with pytest.raises(refused):
                await store.exists("own/f")
            with pytest.raises(refused):
                await store.getsize("own/f")
            assert await store.exists("ok/k")
        asyncio.run(run())
    else:
        with pytest.raises(refused):
            store.listdir("own")
        with pytest.raises(refused):
            "own/f" in store
        with pytest.raises(refused):
            store.getsize("own/f")
        assert "ok/k" in store and store.listdir("ok") == ["k"]


# -- an .h5ad that links to many files: every one is walked, and a hop to an own file is seen wherever it is --------------------

def _hop_files(tmp_path, kind, secret):
    """``outside/hop.h5``: a file (outside the data folders) that leads to ``secret`` by external storage, an external link or a
    virtual-dataset source."""
    import h5py
    out = tmp_path / "outside"
    out.mkdir(exist_ok=True)
    hop = out / "hop.h5"
    size = os.path.getsize(secret)
    with h5py.File(hop, "w") as fh:
        if kind == "storage":
            fh.create_dataset("d", shape=(size,), dtype="u1", external=[(str(secret), 0, size)])
        elif kind == "link":
            fh["d"] = h5py.ExternalLink(str(secret), "/s")
        else:
            layout = h5py.VirtualLayout(shape=(size,), dtype="u1")
            layout[:] = h5py.VirtualSource(str(secret), "s", shape=(size,))
            fh.create_virtual_dataset("d", layout)
    return out, hop


def _link_many(fh, out, count, hop, where="z_evil"):
    import h5py
    for i in range(count):
        _own_h5(out / f"b{i:03d}.h5")
        fh[f"a{i:03d}"] = h5py.ExternalLink(str(out / f"b{i:03d}.h5"), "/s")
    fh[where] = h5py.ExternalLink(str(hop), "/d")


def _own_h5_secret(state):
    state.mkdir(exist_ok=True)
    path = state / "kept.h5"
    _own_h5(path)
    return path


@pytest.mark.parametrize("kind", ["storage", "link", "virtual"])
@pytest.mark.parametrize("count", [3, 63, 70, 200])
def test_a_hop_through_a_linked_file_reaches_an_own_file_however_many_files_are_linked(tmp_path, count, kind):
    import h5py
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    secret = state / "note.json" if kind == "storage" else _own_h5_secret(state)
    state.mkdir(exist_ok=True)
    if kind == "storage":
        secret.write_text(json.dumps({"secret": MARKER}), encoding="utf-8")
    out, hop = _hop_files(tmp_path, kind, secret)
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        _link_many(fh, out, count, hop)
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    with h5py.File(top, "r") as fh:
        with pytest.raises(store_confine.StoreEscapeError):
            store_confine.verify_h5(fh, str(top))


@pytest.mark.parametrize("count", [3, 70])
def test_the_route_refuses_an_h5ad_whose_hop_reaches_an_own_file(tmp_path, monkeypatch, count):
    import h5py
    world = World(tmp_path, monkeypatch, False, False)
    out, hop = _hop_files(tmp_path, "storage", world.target("state"))
    path = world.data / "many.h5ad"
    _h5ad(path)
    with h5py.File(path, "a") as fh:
        _link_many(fh, out, count, hop, where="uns/z_evil")
    response = world.client.get("/api/v1/data/info", query_string={"dataset_path": str(path)})
    assert response.status_code >= 400, (response.status_code, response.get_data(as_text=True)[:200])
    _no_trace(response, "many")


def _verified(top):
    import h5py
    with h5py.File(top, "r") as fh:
        store_confine.verify_h5(fh, str(top))


def test_the_link_lists_of_unchanged_files_are_not_read_again(tmp_path, monkeypatch):
    import h5py
    monkeypatch.setattr(store_confine, "RACY_NS", 0)
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    state.mkdir()
    out = tmp_path / "outside"
    out.mkdir()
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        for i in range(20):
            _own_h5(out / f"b{i}.h5")
            fh[f"a{i}"] = h5py.ExternalLink(str(out / f"b{i}.h5"), "/s")
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    reads = []
    real = store_confine._h5_refs
    monkeypatch.setattr(store_confine, "_h5_refs", lambda handle, tolerant: (reads.append(1), real(handle, tolerant))[1])
    _verified(top)
    first = len(reads)
    assert first == 21                                   # the file and each of the twenty linked files, once
    _verified(top)
    assert len(reads) == first, "a second open reads no object tree again"


def test_a_cached_list_is_resolved_again_at_every_open(tmp_path, monkeypatch):
    import h5py
    monkeypatch.setattr(store_confine, "RACY_NS", 0)
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    secret = _own_h5_secret(state)
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh["beside"] = h5py.ExternalLink("beside.h5", "/s")        # not there yet: HDF5 looks beside this file
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    _verified(top)
    os.symlink(secret, data / "beside.h5")                         # the file's own bytes and identity are the same
    with pytest.raises(store_confine.StoreEscapeError):
        _verified(top)


def test_a_linked_file_rewritten_to_lead_to_an_own_file_is_read_again(tmp_path, monkeypatch):
    import h5py
    monkeypatch.setattr(store_confine, "RACY_NS", 0)
    data, state = tmp_path / "data", tmp_path / "state"
    data.mkdir()
    secret = _own_h5_secret(state)
    out = tmp_path / "outside"
    out.mkdir()
    hop = out / "hop.h5"
    with h5py.File(hop, "w") as fh:
        fh["x"] = np.zeros(3)
    top = data / "t.h5ad"
    with h5py.File(top, "w") as fh:
        fh["l"] = h5py.ExternalLink(str(hop), "/x")
    store_confine.configure(True, lambda: [str(data)], _own_of(state), follow_h5ad_external_files=True)
    _verified(top)
    with h5py.File(hop, "w") as fh:
        fh["x"] = h5py.ExternalLink(str(secret), "/s")
    with pytest.raises(store_confine.StoreEscapeError):
        _verified(top)


# -- a number the file system gives again ---------------------------------------------------------------------------------

@pytest.fixture
def own_and_data(tmp_path):
    """One file and one folder of the server's own, and a data folder, just looked at (what is own is remembered for a moment)."""
    data, users, state = tmp_path / "data", tmp_path / "users" / "users.json", tmp_path / "state"
    for folder in (data, users.parent, state):
        folder.mkdir()
    users.write_text("{}", encoding="utf-8")
    store_confine.configure(True, lambda: [str(data)], own_fn=lambda: ([str(state)], [str(users)]), follow_h5ad_external_files=True)
    assert store_confine.is_own(str(users)) and store_confine.is_own(str(state)) and not store_confine.is_own(str(data))
    return data, users, state


def test_a_new_dataset_with_the_number_a_rewritten_own_file_had_is_no_own_file(own_and_data):
    """A file that is written anew has another number, and the file system may give the old one to the next file made."""
    data, users, _ = own_and_data
    os.rename(users, data / "x.h5ad")                 # a data file with the number the own file had a moment ago
    users.write_text("{}", encoding="utf-8")
    assert os.stat(users).st_ino != os.stat(data / "x.h5ad").st_ino, "precondition"
    assert not store_confine.is_own(str(data / "x.h5ad")) and store_confine.is_own(str(users))
    assert store_confine.check_real(str(data / "x.h5ad"))


def test_a_new_store_with_the_number_an_own_folder_had_is_no_own_folder(own_and_data):
    data, _, state = own_and_data
    os.rename(state, data / "x.zarr")
    state.mkdir()
    assert not store_confine.is_own(str(data / "x.zarr")) and store_confine.is_own(str(state))


def test_an_own_file_under_a_second_name_in_the_data_folder_is_refused(own_and_data):
    data, users, _ = own_and_data
    os.link(users, data / "x.h5ad")
    assert store_confine.is_own(str(data / "x.h5ad"))
    with pytest.raises(store_confine.StoreEscapeError):
        store_confine.check_real(str(data / "x.h5ad"))
