"""A snippet or a command we give to copy: a path or a name in it stays one text, whatever characters it holds."""
import ast
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import types
from pathlib import Path

import h5py
import numpy as np
import pytest

from annzarro.core import layout_thresholds as T
from annzarro.core import h5ad_panel_sets, h5ad_reader, h5ad_write_flag, quoting, store_check
from annzarro.server import access
from annzarro.server.auth import AuthManager
from annzarro.server.core import create_app
from annzarro.tests.core.test_store_check import _array, _encode, _sparse, new_store
from annzarro.tests.server.test_write_flag_routes import flagged

#: Names with quotes, line breaks and other special characters.
TEXTS = {
    "double quote": 'a" + "b', "single quote": "a' + 'b", "line feed": "a\nb", "carriage return": "a\rb",
    "three double": 'a""" + """b', "three single": "a''' + '''b", "backslash at the end": "a\\", "escapes": "a\\n\\x41\\N{BULLET}",
    "braces": "a{0}{x!r}{{", "line separator": "a\u2028b",
}
#: Names with a mark in them.
MARKS = ["a#b", "a?b", "a;b", "a::b", "a\tb", "a\nb", "a\rb"]


def made(folder, column):
    """An atlas in metadata only, with a layer and two columns that are all called after ``column``."""
    path = folder / "atlas.zarr"
    root = new_store(path, x="csr")
    _sparse(root["layers"], column, (50_000_000, 30_000), 101_000_000, "csr")
    _array(root["obs"], column + " numbers", (50_000_000,), "float64", (1 << 20,))
    cat = root["obs"].create_group(column + " codes")
    _encode(cat, "categorical")
    _array(cat, "codes", (50_000_000,), "int64", (1 << 20,))
    _array(cat, "categories", (3,), "int64", (3,))
    unique = root["obs"].create_group(column + " unique")
    _encode(unique, "categorical")
    _array(unique, "codes", (200_000,), "int32", (200_000,))
    _array(unique, "categories", (150_000,), "int64", (150_000,))
    return path


def recipes(path):
    report = store_check.check_store(str(path))
    return sorted((f["code"], f["fix"]) for f in report["findings"] if f.get("fix"))


def told(monkeypatch, store, path):
    """The recipes for the store at ``store``, asked for under the name ``path``: what the file system can hold does not matter."""
    real = store_check._open
    monkeypatch.setattr(store_check, "_open", lambda _, limit: real(str(store), limit))
    return recipes(path)


def program(text):
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            node.value = ""
    return ast.dump(tree)


@pytest.mark.parametrize("text", list(TEXTS))
def test_the_names_of_a_layer_and_of_a_column_stay_one_text(tmp_path, text):
    name = TEXTS[text]
    if "\\" in name:
        pytest.skip("zarr takes a backslash for a path separator: no store has such a name")
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    ordinary, written = recipes(made(tmp_path / "a", "counts")), recipes(made(tmp_path / "b", name))
    assert [c for c, _ in written] == [c for c, _ in ordinary] and "categorical_unique" in [c for c, _ in written]
    for (code, ours), (_, theirs) in zip(ordinary, written):
        assert program(theirs.replace(str(tmp_path / "b"), str(tmp_path / "a"))) == program(ours), (code, theirs)


@pytest.mark.parametrize("text", list(TEXTS))
def test_the_path_stays_one_text(tmp_path, monkeypatch, text):
    if any(mark in TEXTS[text] for mark in store_check.PATH_MARKS):
        pytest.skip("such a path gets no snippet: the marks' test")
    store = made(tmp_path, "counts")
    ordinary = recipes(store)
    path = f"{tmp_path}/{TEXTS[text]}.zarr"
    written = told(monkeypatch, store, path)
    assert [c for c, _ in written] == [c for c, _ in ordinary] and len(written) >= 3
    for (code, ours), (_, theirs) in zip(ordinary, written):
        tree = ast.parse(theirs)
        assert program(theirs) == program(ours), (code, theirs)
        if theirs.startswith("path = "):
            assert tree.body[0].value.value == path, (code, theirs)


@pytest.mark.parametrize("name", MARKS + ["a;\nb"])
@pytest.mark.parametrize("where", ["folder", "dataset"])
def test_a_path_with_such_a_mark_gets_the_advice_and_no_snippet(tmp_path, monkeypatch, name, where):
    holder = f"{tmp_path}/{name}" + (".zarr" if where == "dataset" else "")
    path = holder if where == "dataset" else f"{holder}/atlas.zarr"
    found = told(monkeypatch, made(tmp_path, "counts"), path)
    assert found and len({fix for _, fix in found}) == 1
    fix = found[0][1]
    assert ast.parse(fix).body == [], fix                                   # comments alone
    assert "rename this folder or dataset" in fix and "Close AnnZarro on it" in fix
    assert ast.literal_eval(fix.splitlines()[-1].split("check again: ", 1)[1]) == holder


def test_a_path_typed_from_a_folder_is_given_in_full(tmp_path, monkeypatch):
    for folder in ("plain", "run#2"):
        (tmp_path / folder).mkdir()
        (tmp_path / f"made for {folder[:3]}").mkdir()  # made apart and moved
        shutil.move(str(made(tmp_path / f"made for {folder[:3]}", "counts")), str(tmp_path / folder / "atlas.zarr"))
        monkeypatch.chdir(tmp_path / folder)
        full = os.path.join(os.getcwd(), "atlas.zarr")
        found = recipes("atlas.zarr")
        assert found
        for code, fix in found:
            if folder == "run#2":
                assert ast.literal_eval(fix.splitlines()[-1].split("check again: ", 1)[1]) == os.getcwd(), (code, fix)
            elif fix.startswith("path = "):
                assert ast.parse(fix).body[0].value.value == full, (code, fix)


@pytest.mark.parametrize("above", ["\xfcn\xef c\xf4de", "lab;1"])
def test_a_restricted_user_is_given_no_snippet(tmp_path, monkeypatch, above):
    for name in ("SPARSE_INFO_S", "FLOAT64_INFO_BYTES"):
        monkeypatch.setattr(T, name, 0)
    data = tmp_path / above / "data"
    data.mkdir(parents=True)
    path = data / "in.zarr"
    (tmp_path / "made").mkdir()
    small(tmp_path / "made" / "in.zarr", "counts")
    shutil.move(str(tmp_path / "made" / "in.zarr"), str(path))
    users = tmp_path / "users.json"
    manager = AuthManager(user_file=str(users))
    for name, admin in {"alice": True, "bob": False}.items():
        manager.add_user(name, "pw-for-tests", is_admin=admin)
    app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(data), "log_file": str(tmp_path / "t.log"),
                      "auth_enabled": True, "user_file": str(users), "secret_key": "test-only-secret"})
    access.add_grant(app.config, "bob", "store", str(path), actor="alice")
    access.set_restricted(app.config, "bob", True)

    def asked(name):
        client = app.test_client()
        assert client.post("/login", data={"username": name, "password": "pw-for-tests"}).status_code == 302
        answer = client.get("/api/v1/datasets/details", query_string={"path": str(path) if name == "alice" else "in.zarr"})
        return answer.get_json()["store_check"]["findings"], answer.get_data(as_text=True)

    first, _ = asked("alice")
    assert [f for f in first if f["fix"]]
    found, text = asked("bob")
    assert found and {f["fix"] for f in found} == {None}
    for needle in (above, str(tmp_path)):
        for form in (needle, ascii(needle)[1:-1], json.dumps(needle)[1:-1], json.dumps(ascii(needle)[1:-1])[1:-1]):
            assert form not in text, (form, text)
    assert asked("alice")[0] == first                       # what is kept for everyone is as it was


# --- as they are given -----------------------------------------------------

#: A name with a quote in it.
COLUMN = 'a" + "b'


def small(path, column):
    """A real store of a few cells: the sparse matrix in rows, a layer and two columns called after ``column``."""
    import anndata as ad
    import pandas as pd
    import scipy.sparse as sp
    matrix = sp.csr_matrix(np.arange(60, dtype="float32").reshape(12, 5) % 7)
    obs = pd.DataFrame({column + " numbers": np.arange(12, dtype="float64"), column: [f"c{i}" for i in range(12)]},
                       index=[f"cell{i}" for i in range(12)])
    var = pd.DataFrame(index=[f"g{i}" for i in range(5)])
    ad.AnnData(X=matrix, obs=obs, var=var, layers={column: matrix.copy()}).write_zarr(path)


def holdings(folder, but=()):
    """Every file under ``folder`` by content, but for what lies in the folders ``but``."""
    return {str(f.relative_to(folder)): hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(folder.rglob("*"))
            if f.is_file() and not any(b in f.parents for b in but)}


@pytest.mark.parametrize("folder", ["plain", "a folder", 'my "data', "it's", COLUMN])
def test_the_snippets_do_what_they_say(tmp_path, monkeypatch, folder):
    for name in ("SPARSE_INFO_S", "FLOAT64_INFO_BYTES", "CODES_WARNING_BYTES"):
        monkeypatch.setattr(T, name, 0)
    monkeypatch.setattr(T, "STRING_COLUMN_ROWS", 1)
    home = tmp_path / folder
    home.mkdir()
    (tmp_path / "somebody.txt").write_text("kept")
    path = home / "atlas.zarr"
    small(path, COLUMN)
    found = recipes(path)
    assert {c for c, _ in found} >= {"sparse_wrong_direction", "float64"}, found
    # what the server answers the page with is what the check prints, so running these runs those
    client = create_app({"TESTING": True, "data_dir": str(tmp_path), "log_file": str(tmp_path / "server.log")}).test_client()
    answer = client.get("/api/v1/datasets/details", query_string={"path": str(path)}).get_json()
    assert sorted((f["code"], f["fix"]) for f in answer["store_check"]["findings"] if f.get("fix")) == found, answer
    before = holdings(tmp_path, but=(path, home / "atlas.zarr.new"))
    for code, fix in found:
        if "..." in fix.replace("[...]", ""):                               # an outline, not a program
            continue
        done = subprocess.run([sys.executable, "-c", fix], capture_output=True, text=True, cwd=tmp_path, timeout=120)
        assert done.returncode == 0, (code, fix, done.stderr[-600:])
        assert holdings(tmp_path, but=(path, home / "atlas.zarr.new")) == before, (code, fix)


# --- by their form ---------------------------------------------------------

#: What a text holds when it is Python that somebody is told to run.
CODE = re.compile(r"adata\.|\bzarr\.(?!json)|^path = |read_zarr|write_zarr")
#: What may stand in such a text as it is: AnnData's own names (obs or var, and X, layers, obsm, ...), never a dataset's.
OUR_WORDS = {"axis", "group", "label"}


def put_in_as_they_are(source):
    """Lines of ``source`` where a snippet takes a value that did not go through ``literal()``."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.JoinedStr):
            fixed = "".join(p.value for p in node.values if isinstance(p, ast.Constant))
            if CODE.search(fixed):
                for part in node.values:
                    if isinstance(part, ast.FormattedValue):
                        value = part.value
                        ours = isinstance(value, ast.Name) and value.id in OUR_WORDS
                        passed = isinstance(value, ast.Call) and getattr(value.func, "id", None) in ("literal", "_slot")
                        if not (ours or passed):
                            found.append(node.lineno)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and CODE.search(node.value):
            if re.search(r"""["']\{[a-z_]+\}["']""", node.value):
                found.append(node.lineno)
    return sorted(set(found))


def test_every_snippet_takes_names_through_literal():
    assert put_in_as_they_are(Path(store_check.__file__).read_text(encoding="utf-8")) == []


def test_the_form_is_seen_where_it_is():
    bad = ['f\'adata.{axis}["{name}"]\'', 'f\'path = "{path}"\\n\'', "'slot = \"{group}\"\\nzarr.open(path)'"]
    for source in bad:
        assert put_in_as_they_are(source) == [1], source
    assert put_in_as_they_are("f'adata.{axis}[{literal(name)}]'") == []


# --- the two repair commands -----------------------------------------------

FILE_NAMES = ["plain.h5ad", "a b.h5ad", "a;b.h5ad", "a$b.h5ad", "a'b.h5ad", "-x.h5ad", "(a) $b;c.h5ad"]


def word_back(command):
    """The name the shell takes from ``annzarro store repair ... <name>``, which is the whole of what follows."""
    words = shlex.split(command)
    assert words[:3] == ["annzarro", "store", "repair"] and len(words) == (5 if words[3].startswith("--") else 4), words
    return words[-1]


def told_in(message):
    return message.split("`")[1]


@pytest.mark.parametrize("name", FILE_NAMES)
def test_the_command_after_an_interrupted_save_takes_the_name_as_one_word(tmp_path, monkeypatch, name):
    monkeypatch.setattr(os, "name", "posix")
    path = tmp_path / name
    h5py.File(path, "w").close()
    marker = Path(h5ad_panel_sets.marker_path(str(path), str(tmp_path / "state")))
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"group": "uns/gone"}))
    message = h5ad_panel_sets.interrupted_write(str(path), str(tmp_path / "state"))["message"]
    assert word_back(told_in(message)) == ("./" + name if name.startswith("-") else name)


@pytest.mark.parametrize("name", FILE_NAMES)
def test_the_command_for_a_mark_left_behind_takes_the_name_as_one_word(tmp_path, monkeypatch, name):
    def marked(*a, **kw):
        raise OSError("unable to open file: file is already open for write")
    monkeypatch.setattr(os, "name", "posix")
    path = tmp_path / name
    h5py.File(path, "w").close()
    monkeypatch.setattr(h5ad_write_flag, "write_flag_set", lambda _: True)
    monkeypatch.setattr(h5py, "File", marked)
    with pytest.raises(h5ad_write_flag.StaleWriteFlagError) as err:
        h5ad_reader._open(str(path))
    assert word_back(told_in(str(err.value))) == ("./" + name if name.startswith("-") else name)


@pytest.mark.parametrize("name,word", [("plain.h5ad", "plain.h5ad"), ("a b.h5ad", '"a b.h5ad"'), ("a&b.h5ad", '"a&b.h5ad"'),
                                       ("a$b.h5ad", "FILE"), ("100%.h5ad", "FILE"), ("a`b.h5ad", "FILE"), ("-a b", '"./-a b"'),
                                       ("a\u201c.h5ad", "FILE"), ("a\u201d b \u201c.h5ad", "FILE"), ("a\u201e.h5ad", "FILE")])
def test_on_windows_some_names_are_left_out(name, word):
    assert quoting.shell_word(name, windows=True) == word


# --- who is told what ------------------------------------------------------

#: A folder above a grant, and a part of its name.
ABOVE, PART = "it's \xfcn-there", "n-there"


@pytest.mark.skipif(os.name == "nt", reason="needs flock and signals")
def test_a_restricted_user_is_told_no_folder_above_a_marked_file(tmp_path, monkeypatch):
    data = tmp_path / ABOVE / "data"
    data.mkdir(parents=True)
    path = data / "in.h5ad"
    shutil.move(flagged(tmp_path, "made.h5ad"), path)                   # really marked, by a writer that was killed
    users = tmp_path / "users.json"
    manager = AuthManager(user_file=str(users))
    for name, admin in {"alice": True, "bob": False}.items():
        manager.add_user(name, "pw-for-tests", is_admin=admin)
    app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(data), "log_file": str(tmp_path / "t.log"),
                      "auth_enabled": True, "user_file": str(users), "secret_key": "test-only-secret",
                      "server": {"dataset_panel_sets": {"write": "all"}}})
    access.add_grant(app.config, "bob", "store", str(path), actor="alice")
    access.set_restricted(app.config, "bob", True)
    # a layer with moments, for the Refresh
    from annzarro.core import moments_cache
    folder = Path(moments_cache.dataset_dir(str(path)))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "x.npz").write_bytes(b"")
    monkeypatch.setattr(moments_cache, "_load", lambda _: types.SimpleNamespace(meta={"layer": "X"}))

    def asked(who, spelled):
        client = app.test_client()
        assert client.post("/login", data={"username": who, "password": "pw-for-tests"}).status_code == 302
        query = {"dataset_path": spelled, "path": spelled, "q": "in", "folder": ""}
        replies = {}
        for url in ("/api/v1/data/info", "/api/v1/data/obs", "/api/v1/data/genes", "/api/v1/datasets/info",
                    "/api/v1/datasets/details", "/api/v1/core/datasets", "/api/v1/datasets/text-search",
                    "/api/v1/dataset/panel-sets",
                    "/api/v1/dataset/panel-sets/write-check"):
            replies[url] = client.get(url, query_string=query)
        replies["refresh"] = client.post("/api/v1/data/refresh", query_string=query)
        return {url: (r.status_code, r.get_data(as_text=True)) for url, r in replies.items()}

    theirs = asked("bob", "in.h5ad")                   # first: a second Refresh so soon is only scheduled
    for url, (status, text) in theirs.items():
        assert PART not in text and str(tmp_path) not in text, (url, status, text)
    status, text = theirs["refresh"]
    assert status == 200 and "--clear-write-flag in.h5ad" in json.loads(text)["reference_stale"]["X"]["error"], text
    assert theirs["/api/v1/dataset/panel-sets/write-check"][0] == 200
    status, text = asked("alice", str(path))["/api/v1/data/info"]
    assert status == 409 and "--clear-write-flag in.h5ad" in text, text
    assert PART not in text, text                      # the administrator too is given the name alone


@pytest.mark.skipif(os.name == "nt", reason="needs flock and signals")
def test_the_command_outside_a_request_takes_the_name_alone(tmp_path):
    (tmp_path / ABOVE).mkdir()
    path = tmp_path / ABOVE / "in.h5ad"
    shutil.move(flagged(tmp_path, "made.h5ad"), path)
    with pytest.raises(h5ad_write_flag.StaleWriteFlagError) as err:
        h5ad_reader._open(str(path))
    assert word_back(told_in(str(err.value))) == "in.h5ad" and PART not in str(err.value)
