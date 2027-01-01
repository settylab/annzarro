"""A local path goes to zarr as a store: ``store_confine.local_store(path)`` for a folder, the store of ``core/remote.py`` for an address, or
the store of an open array."""
import ast
import pathlib

PACKAGE = pathlib.Path(__file__).resolve().parents[2]
OPENS = {"open", "open_group", "open_array", "open_consolidated", "open_like", "consolidate_metadata", "group", "create", "create_group", "create_array",
         "save", "save_array", "save_group", "load", "array", "empty", "zeros", "ones", "full", "tree", "copy_store"}
#: What makes a store. ``FSStore`` and ``_fsspec_store`` are for addresses, in ``core/remote.py`` alone.
MAKERS = {"local_store", "repairing()"}
REMOTE = {"_fsspec_store", "FSStore"}
#: Functions of anndata and fsspec that open by a path.
OTHERS = {"read_zarr", "write_zarr", "get_mapper", "url_to_fs", "FSMap"}


def _maker(node):
    """The name of the function a call goes to; with ``()`` where that is itself the result of a call."""
    called = node.func
    if isinstance(called, ast.Call):
        return _maker(called) + "()"
    return getattr(called, "attr", "") or getattr(called, "id", "")


def _is_store(node, scope, makers):
    if isinstance(node, ast.Call):
        return _maker(node) in makers
    if isinstance(node, ast.Attribute):
        return node.attr == "store"
    if isinstance(node, ast.Name):
        given = [n.value for n in ast.walk(scope) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == node.id for t in n.targets)]
        return bool(given) and all(_is_store(value, scope, makers) for value in given if not (isinstance(value, ast.Name) and value.id == node.id))
    return False


def paths_as_text(source, remote=False):
    """The lines that hand zarr (or anndata, or fsspec) something else than a store."""
    tree, found = ast.parse(source), set()
    makers = MAKERS | (REMOTE if remote else set())
    modules = {"zarr"} | {a.asname for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names if a.name.split(".")[0] == "zarr" and a.asname}
    direct = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == "zarr" for a in n.names}
    inner = {}
    for scope in (n for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef))):       # the innermost comes last
        inner.update({call: scope for call in ast.walk(scope) if isinstance(call, ast.Call)})
    for call, scope in inner.items():
        name, owner = _maker(call), getattr(getattr(call.func, "value", None), "id", None)
        if name in OTHERS and not remote:
            found.add(call.lineno)
        elif name in OPENS and (owner in modules or isinstance(call.func, ast.Name) and name in direct):
            store = next((k.value for k in call.keywords if k.arg == "store"), call.args[0] if call.args else None)
            if not _is_store(store, scope, makers):
                found.add(call.lineno)
    return sorted(found)


def test_the_look_finds_a_path_and_leaves_a_store():
    wrong = ("import zarr\nimport zarr as z\nfrom zarr import open_group\nzarr.open_group(path)\nz.open(str(path), mode='r')\nopen_group(os.fspath(p))\n"
             "zarr.consolidate_metadata(path)\nzarr.open_array(store=path)\nzarr.open_group(f'{a}/b')\nanndata.read_zarr(path)\nadata.write_zarr(path)\n"
             "def f(store):\n    zarr.open_group(store)\nstore = path\nzarr.open_group(store)\nzarr.open_group(Path(p))\nfsspec.get_mapper(p)\n")
    assert paths_as_text(wrong) == [4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 16, 17]
    right = ("import zarr\nzarr.open_group(local_store(path), mode='r')\nstore = confine.local_store(path, read_only=False)\nzarr.consolidate_metadata(store)\n"
             "zarr.open_array(store=array.store, path=p)\nzarr.open_group(repairing(cls)(path))\nother.open_group(path)\nopen(path)\n")
    assert paths_as_text(right) == []


def test_no_path_goes_to_zarr_as_text():
    program = [p for p in PACKAGE.rglob("*.py") if not {"tests", "desktop", "node_modules"} & set(p.relative_to(PACKAGE).parts)]
    assert len(program) > 80, "the files were not found"
    found = [f"{p.relative_to(PACKAGE).as_posix()}:{line}" for p in sorted(program)
             for line in paths_as_text(p.read_text(encoding="utf-8"), remote=p.relative_to(PACKAGE).as_posix() in ("core/remote.py", "core/fingerprint.py"))]
    assert not found, "hand zarr store_confine.local_store(path): " + ", ".join(found)
