"""
The desktop app ships the server frozen with PyInstaller
(annzarro/desktop/server/annzarro-server.spec), which takes its file lists
from annzarro.desktop.freeze. An earlier copy-the-repository approach left out
annzarro/config/*.yaml, without which the server refuses to start ("no
built-in production.yaml"), and the third-party licenses. These tests check
the lists without running PyInstaller; CI builds and smoke-tests the real
binary (.github/workflows/build.yml).
"""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

from annzarro.desktop import freeze

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
ELECTRON = os.path.join(ROOT, "annzarro", "desktop", "electron")


@pytest.fixture(scope="module")
def bundled():
    """Destination path of every bundled data file, as the frozen app sees it."""
    return {os.path.join(dest, os.path.basename(src)).replace(os.sep, "/")
            for src, dest in freeze.datas()}


def test_built_in_config_defaults_are_bundled(bundled):
    for name in ("base.yaml", "production.yaml", "development.yaml", "schema.yaml"):
        assert f"annzarro/config/{name}" in bundled


def test_third_party_licenses_and_license_are_bundled(bundled):
    assert "annzarro/THIRD_PARTY_LICENSES/README.md" in bundled
    assert "./LICENSE" in bundled


def test_trademark_notice_ships_next_to_the_license(bundled):
    import json
    try:
        import tomllib
    except ModuleNotFoundError:  # Python < 3.11 has no tomllib
        tomllib = None
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    assert os.path.isfile(os.path.join(root, "TRADEMARKS.md"))
    if tomllib is not None:
        with open(os.path.join(root, "pyproject.toml"), "rb") as handle:
            # license-files puts it in the wheel's dist-info/licenses and in the sdist, beside LICENSE
            assert {"LICENSE", "TRADEMARKS.md"} <= set(tomllib.load(handle)["project"]["license-files"])
    assert "./TRADEMARKS.md" in bundled
    with open(os.path.join(root, "annzarro", "desktop", "electron", "package.json"), encoding="utf-8") as handle:
        extra = {item["to"] for item in json.load(handle)["build"]["extraResources"] if isinstance(item, dict)}
    assert {"LICENSE", "TRADEMARKS.md"} <= extra


def test_frontend_is_bundled_where_the_server_looks(bundled):
    assert "annzarro/templates/index.html" in bundled
    assert "annzarro/static/js/config.js" in bundled
    assert any(p.startswith("annzarro/static/vendor/") for p in bundled)


def test_no_tests_or_secrets_are_bundled(bundled):
    assert not any("/tests/" in p or "users.json" in p for p in bundled)


def test_hidden_imports_cover_the_server_but_not_tests_or_desktop():
    names = freeze.hiddenimports()
    for module in ("annzarro.cli", "annzarro.server.core",
                   "annzarro.server.routes.data_routes", "annzarro.core.h5ad_reader"):
        assert module in names
    assert not [n for n in names if n.startswith(freeze.EXCLUDED_SUBPACKAGES)]


def test_hidden_imports_include_waitress():
    """`annzarro start` serves through waitress, imported inside a function."""
    names = freeze.hiddenimports()
    assert "waitress" in names and "waitress.server" in names


@pytest.mark.parametrize("agents", [False, True])
def test_server_does_not_import_the_excluded_packages(agents, tmp_path):
    """EXCLUDES drops numba, most of scipy ... from the bundle;
    that only works while the server never imports them, also lazily while
    serving requests. (numpy.testing and numpy.f2py looked unused but scipy
    imports them through its array-API shim.) ``cryptography`` is in the bundle:
    the server imports it when agents are on, to make its key, and never when
    they are off."""
    modules = [n for n in freeze.hiddenimports() if n != "annzarro.server.gunicorn_config"]
    data = os.path.join(ROOT, "annzarro", "tests", "data")
    # zarr 2 cannot read the v3 fixture (the bundle ships zarr 3).
    import zarr
    stores = ["fixture_small.zarr"]
    if int(zarr.__version__.split(".")[0]) >= 3:
        stores.append("fixture_small_v3.zarr")
    # The bundle has no optional extras (dask, the [remote] stores); hide
    # them as the bundle would, or the readers' optional imports pull in
    # scipy.fft, linalg ... through dask.
    code = f"""
import importlib, json, os, sys, urllib.parse
for m in ("dask", "fsspec", "s3fs", "gcsfs", "aiohttp"):
    sys.modules[m] = None
excluded = {freeze.EXCLUDES!r}
def loaded():
    return {{m for m in sys.modules for e in excluded if m == e or m.startswith(e + ".")}}
# What scipy itself imports with scipy.sparse depends on its version (scipy
# before 1.15, as on an old Python, loads csgraph and linalg eagerly). The bundle
# is built with a current scipy and the frozen-server smoke test runs it; here
# only what annzarro's own code adds counts.
import scipy.sparse
baseline = loaded()
for m in {modules!r}:
    importlib.import_module(m)
from annzarro.server.core import create_app
client = create_app({{"TESTING": True, "data_dir": {data!r}, "state_dir": {str(tmp_path / "state")!r}, "auth_enabled": False,
                     "user_file": {str(tmp_path / "state" / "users.json")!r},
                     "_serves_entrance": {agents}, "port": 47000, "agent": {{"connections": {agents}}}}}).test_client()
for store in {stores!r}:
    q = urllib.parse.quote(os.path.join({data!r}, store), safe="")
    for url in ("/api/v1/datasets", f"/api/v1/data/info?dataset_path={{q}}",
                f"/api/v1/data/genes?dataset_path={{q}}", f"/api/v1/data/cells?dataset_path={{q}}",
                f"/api/v1/data/X?dataset_path={{q}}&cols=0,1", f"/api/v1/data/X?dataset_path={{q}}&rows=0",
                f"/api/v1/data/obs?dataset_path={{q}}", f"/api/v1/data/var?dataset_path={{q}}",
                f"/api/v1/data/dataset_structure?dataset_path={{q}}"):
        r = client.get(url)
        assert r.status_code == 200, (url, r.status_code, r.get_data()[:300])
print(json.dumps([sorted(loaded() - baseline), "cryptography" in sys.modules, client.get("/api/v1/agent/hello").status_code]))
"""
    (tmp_path / "state").mkdir(mode=0o700)
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                         text=True, encoding="utf-8", timeout=300)
    assert out.returncode == 0, out.stderr[-3000:]
    assert json.loads(out.stdout.strip().splitlines()[-1]) == [[], agents, 200 if agents else 404], out.stdout


def test_app_version_follows_the_python_package():
    """The release workflow names assets after package.json's version and
    checks it against the tag; bump_version.py keeps both in step."""
    with open(os.path.join(ROOT, "pyproject.toml")) as f:
        py_version = re.search(r'^version\s*=\s*"([^"]+)"', f.read(), re.M).group(1)
    with open(os.path.join(ELECTRON, "package.json")) as f:
        assert json.load(f)["version"] == py_version


def test_electron_ships_the_frozen_server_and_starts_it_on_loopback():
    with open(os.path.join(ELECTRON, "package.json")) as f:
        build = json.load(f)["build"]
    assert {"from": "server/annzarro-server", "to": "server", "filter": ["**/*"]} \
        in build["extraResources"]
    with open(os.path.join(ELECTRON, "main.js")) as f:
        main = f.read()
    assert "const HOST = '127.0.0.1';" in main
    assert "host: HOST" in main
    # the arguments themselves: annzarro/tests/js/desktop-state.test.mjs
    with open(os.path.join(ELECTRON, "state-logic.js")) as f:
        logic = f.read()
    for arg in ("'--host', host", "'--auth-disabled'", "'--no-browser'", "'--state-dir'"):
        assert arg in logic
    assert "state-logic.js" in build["files"]


def test_windows_icon_has_a_256px_image():
    """electron-builder refuses a Windows icon without a 256x256 image; the
    committed one used to hold only 16x16."""
    with open(os.path.join(ELECTRON, "icons", "icon.ico"), "rb") as f:
        data = f.read()
    count = int.from_bytes(data[4:6], "little")
    widths = [data[6 + 16 * i] or 256 for i in range(count)]  # 0 means 256
    assert 256 in widths, widths


def test_electron_build_is_trimmed():
    """One locale, maximum compression, only the app's own files in app.asar
    (devDependencies such as playwright-core never are)."""
    with open(os.path.join(ELECTRON, "package.json")) as f:
        build = json.load(f)["build"]
    assert build["electronLanguages"] == ["en-US"]
    assert build["compression"] == "maximum"
    assert build["asar"] is True
    names = [p if isinstance(p, str) else p["from"] for p in build["files"]]          # an entry may be {from, to, filter}
    assert not [p for p in names if "node_modules" in p or p.startswith("test")]


def _files_the_shell_loads(start="main.js"):
    """Every file of the app's own folder reached from ``start``: `require('./x')` and `path.join(__dirname, 'x', ...)`, followed
    through the scripts. The server's folder is no part of app.asar (extraResources)."""
    seen, todo = set(), [start]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        if not name.endswith(".js"):
            continue
        with open(os.path.join(ELECTRON, *name.split("/")), encoding="utf-8") as f:
            source = f.read()
        for wanted in re.findall(r"""require\(\s*['"]\./([^'"]+)['"]\s*\)""", source):
            todo.append(wanted if os.path.splitext(wanted)[1] else wanted + ".js")
        for parts in re.findall(r"""path\.join\(\s*__dirname((?:\s*,\s*['"][^'"]+['"])+)\s*\)""", source):
            todo.append("/".join(re.findall(r"""['"]([^'"]+)['"]""", parts)))
    return {name for name in seen if name.split("/")[0] != "server"}


def _not_packed(files):
    folders = tuple(p[:-len("**/*")] for p in files if p.endswith("/**/*"))
    return sorted(name for name in _files_the_shell_loads() if name not in files and not (name + "/").startswith(folders))


def test_every_file_the_shell_loads_is_packed():
    """A script or preload missing from `build.files` works from a checkout and fails only in the built app."""
    with open(os.path.join(ELECTRON, "package.json")) as f:
        entries = json.load(f)["build"]["files"]
    named = [p for p in entries if isinstance(p, str)]
    copied = [(p["from"], name) for p in entries if not isinstance(p, str) for name in p["filter"]]      # {from, to, filter}
    files = named + [name for _, name in copied]
    assert {"main.js", "preload.js", "settings-preload.js", "loading.html", "error.html"} <= _files_the_shell_loads()
    assert _not_packed(files) == []
    for name in ("preload.js", "settings-preload.js", "tray.js", "server-env.json", "error.html"):
        assert _not_packed([f for f in files if f != name]) == [name], "the check notices a file that is left out"
    assert [f for f in named if "*" not in f and not os.path.exists(os.path.join(ELECTRON, f))] == []
    assert [c for c in copied if not os.path.exists(os.path.join(ELECTRON, *c))] == []


def test_server_tags_responses_with_the_desktop_instance(monkeypatch, tmp_path):
    """The desktop app trusts only the server that carries its launch token:
    two launches that pick the same free port at once must not adopt each
    other's server."""
    from annzarro.server.core import create_app
    config = {"TESTING": True, "data_dir": str(tmp_path)}
    monkeypatch.setenv("ANNZARRO_INSTANCE_ID", "launch-123")
    tagged = create_app(config).test_client().get("/api/v1/datasets")
    assert tagged.headers.get("X-AnnZarro-Instance") == "launch-123"
    monkeypatch.delenv("ANNZARRO_INSTANCE_ID")
    plain = create_app(config).test_client().get("/api/v1/datasets")
    assert "X-AnnZarro-Instance" not in plain.headers


# --- Licences -------------------------------------------------------------

def _notices():
    return _script("notices")


def _script(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        f"annzarro_desktop_{name}", os.path.join(ROOT, "annzarro", "desktop", "scripts", f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_readline_is_excluded_from_the_frozen_server():
    """The Linux v0.4.0 bundle shipped GNU Readline (GPL-3.0), pulled in by
    PyInstaller through Python's readline module (only `flask shell` imports
    it). Excluding the modules keeps libreadline and libtinfo out."""
    assert {"readline", "rlcompleter"} <= set(freeze.EXCLUDES)


def _build_server():
    return _script("build_server")


@pytest.mark.parametrize("version,text,good", [
    ((3, 5, 0, 9, 0), "OpenSSL 3.5.9 29 Sep 2026", True), ((4, 0, 0, 1, 0), "OpenSSL 4.0.1", True),
    ((3, 0, 0, 2, 0), "OpenSSL 3.0.2 15 Mar 2022", False), ((3, 4, 0, 9, 0), "OpenSSL 3.4.9", False), ((4, 0, 0, 0, 0), "LibreSSL 4.0.0", False)])
def test_the_app_is_built_with_an_openssl_that_has_the_post_quantum_key_exchange(version, text, good):
    problem = _build_server().openssl_problem(version, text)
    assert (problem is None) is good and (good or (text in problem and "3.5 or later" in problem))


def test_a_build_with_an_old_openssl_stops_before_it_makes_anything(monkeypatch):
    build = _build_server()
    monkeypatch.setattr(build.ssl, "OPENSSL_VERSION_INFO", (3, 0, 0, 2, 0))
    monkeypatch.setattr(build.ssl, "OPENSSL_VERSION", "OpenSSL 3.0.2 15 Mar 2022")
    monkeypatch.setattr(build, "run", lambda *a, **k: pytest.fail("a command ran"))
    monkeypatch.setattr(build.shutil, "rmtree", lambda *a, **k: pytest.fail("a folder was removed"))
    monkeypatch.setattr(build.venv, "create", lambda *a, **k: pytest.fail("an environment was made"))
    with pytest.raises(SystemExit, match="OpenSSL 3.0.2"):
        build.main([])


@pytest.mark.skipif(os.name == "nt" or not shutil.which("openssl"), reason="needs a shell and the openssl program")
def test_the_record_of_certificates_tells_a_refused_one_from_an_accepted_one(tmp_path, capfd):
    """The two controls, with this checkout in place of the frozen program; no site outside is asked."""
    program = tmp_path / "annzarro-server"
    program.write_text(f'#!/bin/sh\nPYTHONPATH="{ROOT}" exec "{sys.executable}" -m annzarro.cli "$@"\n')
    program.chmod(0o700)
    assert _script("certificate_check").main([str(program), "--site", ""]) == 0
    said = capfd.readouterr().out
    assert "an unknown certificate: NOT TRUSTED (as it must be)" in said and "with --ca: ACCEPTED (as it must be)" in said, said


def test_the_app_holds_one_exact_truststore_by_its_hash(monkeypatch):
    from annzarro.utils.site_certificates import OLDEST
    build, ran = _build_server(), []
    pins = [line for line in build.PINS.read_text().splitlines() if not line.startswith("#")]
    pin = re.fullmatch(r"truststore==(\d+)\.(\d+)\.(\d+)( --hash=sha256:[0-9a-f]{64}){1,2}", "\n".join(pins))
    assert pin and tuple(map(int, pin.groups()[:3])) >= OLDEST

    class Enough(Exception):
        pass

    def run(cmd, **how):
        ran.append([str(part) for part in cmd])
        if str(build.REPO) in ran[-1]:
            raise Enough
    monkeypatch.setattr(build, "run", run)
    monkeypatch.setattr(build, "openssl_problem", lambda *a: None)
    monkeypatch.setattr(build.shutil, "rmtree", lambda *a, **k: None)
    monkeypatch.setattr(build.venv, "create", lambda *a, **k: None)
    with pytest.raises(Enough):
        build.main([])
    assert ran[-2][-4:] == ["--no-deps", "--require-hashes", "-r", str(build.PINS)] and "--upgrade" not in ran[-1]


def test_only_the_intel_mac_build_holds_the_library_for_keys_back():
    build = _build_server()
    plain = [str(build.REPO), "pyinstaller>=6.10"]
    assert build.requirements("darwin", "x86_64") == plain + ["cryptography>=48,<49"]
    for system, machine in (("darwin", "arm64"), ("linux", "x86_64"), ("win32", "AMD64")):
        assert build.requirements(system, machine) == plain


def test_the_library_for_keys_is_in_the_bundle_and_berkeley_db_is_not():
    assert "cryptography" not in freeze.EXCLUDES and {"_dbm", "_gdbm"} <= set(freeze.EXCLUDES)
    for name in ("_dbm.cpython-313-x86_64-linux-gnu.so", "_gdbm.cpython-313-darwin.so", "libdb-6.0.so"):
        assert _notices().forbidden(name), name


@pytest.mark.parametrize("said,taken", [
    ("MIT OR Apache-2.0", ["Apache-2.0"]), ("Apache-2.0 OR GPL-2.0-only", ["Apache-2.0"]), ("MIT", ["MIT"]),
    ("(MIT OR Apache-2.0) AND Unicode-3.0", ["Apache-2.0", "Unicode-3.0"]), ("Apache-2.0 WITH LLVM-exception", ["Apache-2.0 WITH LLVM-exception"]),
    ("GPL-2.0-only", None), ("MIT AND GPL-3.0-or-later", None), ("", None)])
def test_of_a_crates_licences_one_that_may_ship_is_taken(said, taken):
    assert _notices().crate_licence(said) == taken


def _bundle(tmp_path, crates):
    """What a build with one package collected whose binary contains OpenSSL and these crates ``{name: licence}``."""
    info = tmp_path / "site" / "keys-1.0.dist-info"
    (info / "sboms").mkdir(parents=True)
    (info / "METADATA").write_text("Name: keys\nVersion: 1.0\nLicense-Expression: BSD-3-Clause\n")
    (info / "LICENSE").write_text("keys licence\n")
    (info / "RECORD").write_text("keys/_rust.so,,\n")
    parts = [{"name": n, "version": "1.0", "purl": f"pkg:cargo/{n}@1.0", "licenses": [{"expression": x}]} for n, x in crates.items()]
    (info / "sboms" / "rust.json").write_text(json.dumps({"components": parts}))
    (info / "sboms" / "sbom.json").write_text(json.dumps({"components": [{"name": "openssl", "version": "4.1.1", "purl": "pkg:generic/openssl@4.1.1?x"}]}))
    (tmp_path / "site" / "keys").mkdir()
    (tmp_path / "site" / "keys" / "_rust.so").write_text("")
    build = tmp_path / "build"
    build.mkdir()
    (build / "COLLECT-00.toc").write_text(repr(("dist", [("keys/_rust.so", str(tmp_path / "site" / "keys" / "_rust.so"), "EXTENSION")])))
    (build / "PYZ-00.toc").write_text("('x.pyz', [])")
    return tmp_path / "server", build, tmp_path / "site", tmp_path / "python"


def test_notices_name_what_is_inside_a_packages_binary_and_inside_the_interpreter(tmp_path):
    notices = _notices()
    where = _bundle(tmp_path, {"base64": "MIT OR Apache-2.0", "pem": "MIT"})
    inventory = {e["component"]: e for e in notices.write_notices(*where, built_in=("_ssl", "_sqlite3", "readline", "math"))}
    notes = where[0] / notices.OUT_NAME
    assert inventory["2 Rust crates in keys"]["licence"] == "Apache-2.0 AND MIT"
    assert "Crichton" not in (notes / "native" / "rust-pem-LICENSE.txt").read_text() and (notes / "native" / "apache-2.0.txt").is_file()
    assert inventory["OpenSSL 4.1.1 in keys"]["licence"] == "Apache-2.0"
    assert (notes / "python-packages" / "keys-1.0" / "sboms" / "rust.json").is_file()
    assert {"OpenSSL", "SQLite", "libedit"} <= set(inventory) and "math" not in str(sorted(inventory))
    check = _script("licence_check")
    for entry in inventory.values():
        assert check.classify(entry["licence"]) in ("ok", "exception"), entry
        for f in entry["notice"].split(", "):
            assert (notes / f).exists(), f


@pytest.mark.parametrize("crates,options,message", [
    ({"strict": "GPL-3.0-only"}, {}, "no licence that may ship"), ({"new-one": "MIT"}, {}, "no notice known"), ({"silent": ""}, {}, "no licence that may ship"),
    ({}, {"built_in": ("readline",), "gnu_readline": True}, "GNU Readline")])
def test_what_nobody_accounts_for_inside_a_binary_stops_the_build(tmp_path, crates, options, message):
    with pytest.raises(SystemExit, match=message):
        _notices().write_notices(*_bundle(tmp_path, crates), **options)


@pytest.mark.parametrize("left", ["no folder", "an empty folder", "lists that name nothing"])
def test_the_library_for_keys_without_lists_of_its_components_stops_the_build(tmp_path, left):
    """Its binary contains OpenSSL and Rust crates, which would ship unnamed."""
    where = _bundle(tmp_path, {"base64": "MIT OR Apache-2.0"})
    info = tmp_path / "site" / "keys-1.0.dist-info"
    (info / "METADATA").write_text("Name: cryptography\nVersion: 1.0\nLicense-Expression: BSD-3-Clause\n")
    assert "OpenSSL 4.1.1 in cryptography" in {e["component"] for e in _notices().write_notices(*where)}
    for path in (info / "sboms").glob("*.json"):
        if left == "lists that name nothing":
            path.write_text('{"components": []}')
        else:
            path.unlink()
    if left == "no folder":
        (info / "sboms").rmdir()
    with pytest.raises(SystemExit, match="cryptography: its wheel has no component lists"):
        _notices().write_notices(*where)


def test_every_notice_of_the_tables_is_there():
    notices = _notices()
    files = {f for entry in notices.BUILT_IN.values() for f in entry[2]} | set(notices.CRATE_NOTICES.values()) | {notices.APACHE}
    assert not [f for f in files if not (notices.NOTICES_SRC / f).is_file()]


def test_the_workflow_builds_with_the_python_that_has_it_and_checks_the_entrance():
    with open(os.path.join(ROOT, ".github", "workflows", "build.yml"), encoding="utf-8") as f:
        text = f.read()
    assert re.search(r"APP_PYTHON: '3\.13\.\d+'", text) and '"$py" annzarro/desktop/scripts/build_server.py' in text
    assert re.search(r"smoke_server\.py .*--agents", text)


def test_gpl_and_unknown_native_libraries_stop_the_build(tmp_path):
    notices = _notices()
    for name in ("libreadline.so.8", "libtinfo.so.6", "libncursesw.so.6", "libhistory.so.8",
                 "readline.cpython-311-x86_64-linux-gnu.so"):
        assert notices.forbidden(name), name
    for name in ("libssl.so.3", "libcrypto-3.dll", "libffi.so.8", "libz.1.3.2.dylib",
                 "libbz2.so.1.0", "liblzma.so.5", "libuuid.so.1", "libstdc++.so.6",
                 "libgcc_s.so.1", "libpython3.11.so.1.0", "python311.dll", "VCRUNTIME140.dll",
                 "api-ms-win-crt-time-l1-1-0.dll", "libscipy_openblas64_-32a4b2a6.so",
                 "libaec-a27cf049.so.0.1.4", "libcrc32c-7ebc40c5.so.1.1.0"):
        assert not notices.forbidden(name), name
        entry = notices.native_entry(name)
        assert entry, name
        for f in entry[3]:
            assert (notices.NOTICES_SRC / f).is_file(), f

    # A frozen build that collected readline, or a library nobody knows.
    site = tmp_path / "site"
    site.mkdir()
    build = tmp_path / "build"
    build.mkdir()
    (build / "PYZ-00.toc").write_text("('x.pyz', [])")
    for lib, message in (("libreadline.so.8", "must not be bundled"),
                         ("libmystery.so.1", "no licence notice known")):
        (build / "COLLECT-00.toc").write_text(repr(("dist", [(lib, f"/usr/lib/{lib}", "BINARY")])))
        with pytest.raises(SystemExit, match=message):
            notices.write_notices(tmp_path / "server", build, site, tmp_path / "python")


def test_notices_collect_cpython_packages_and_native_libraries(tmp_path):
    notices = _notices()
    site = tmp_path / "site"
    info = site / "demo-1.2.dist-info"
    (info / "licenses").mkdir(parents=True)
    (info / "METADATA").write_text("Name: demo\nVersion: 1.2\nLicense-Expression: BSD-3-Clause\n")
    (info / "licenses" / "LICENSE.txt").write_text("demo licence\n")
    (site / "demo").mkdir()
    (site / "demo" / "__init__.py").write_text("")
    (site / "demo" / "_ext.so").write_text("")
    (info / "RECORD").write_text("demo/__init__.py,,\ndemo/_ext.so,,\n")
    prefix = tmp_path / "python"
    (prefix / "lib" / "python3.11" / "lib-dynload").mkdir(parents=True)
    (prefix / "lib" / "python3.11" / "LICENSE.txt").write_text("PSF licence\n")
    build = tmp_path / "build"
    build.mkdir()
    (build / "COLLECT-00.toc").write_text(repr(("dist", [
        # Windows TOCs name files with backslashes; the inventory uses '/'.
        ("demo\\_ext.so", str(site / "demo" / "_ext.so"), "EXTENSION"),
        ("libssl.so.3", "/usr/lib/libssl.so.3", "BINARY"),
        ("lib-dynload/_ssl.so", str(prefix / "lib" / "python3.11" / "lib-dynload" / "_ssl.so"),
         "EXTENSION"),
    ])))
    (build / "PYZ-00.toc").write_text(repr(("x.pyz", [
        ("demo", str(site / "demo" / "__init__.py"), "PYMODULE"),
    ])))
    out = tmp_path / "server"
    inventory = notices.write_notices(out, build, site, prefix, exe_name="annzarro-server")
    notes = out / notices.OUT_NAME
    assert (notes / "python" / "LICENSE.txt").read_text() == "PSF licence\n"
    assert (notes / "python-packages" / "demo-1.2" / "LICENSE.txt").read_text() == "demo licence\n"
    assert (notes / "native" / "openssl-LICENSE.txt").is_file()
    index = (notes / "README.txt").read_text()
    assert "demo 1.2" in index and "BSD-3-Clause" in index and "OpenSSL" in index
    by = {e["component"]: e for e in inventory}
    assert by["demo 1.2"]["files"] == ["_internal/demo/_ext.so", "annzarro-server:demo"]
    assert by["OpenSSL"]["files"] == ["_internal/libssl.so.3"]
    assert "_internal/lib-dynload/_ssl.so" in inventory[0]["files"]  # CPython
    assert json.loads((notes / "inventory.json").read_text()) == inventory


def test_build_writes_the_notices_and_mac_app_ships_electron_licences():
    with open(os.path.join(ROOT, "annzarro", "desktop", "scripts", "build_server.py")) as f:
        assert "notices.write_notices(" in f.read()
    with open(os.path.join(ELECTRON, "package.json")) as f:
        mac = json.load(f)["build"]["mac"]
    shipped = {r["to"] for r in mac["extraResources"]}
    assert {"LICENSE.electron.txt", "LICENSES.chromium.html", "LICENSES.macos-frameworks.txt"} <= shipped
    for r in mac["extraResources"]:
        assert os.path.exists(os.path.join(ELECTRON, r["from"])) or \
            r["from"].startswith("node_modules/electron/dist/"), r["from"]


def test_plotly_bundled_licences_are_complete():
    """The trimmed plotly bundle holds BSD-3, ISC, BSD-2, Zlib and Unlicense modules,
    not only MIT ones (v0.4.0 said 'all MIT except ieee754'), and none of the
    mapping libraries it no longer contains."""
    lic_dir = os.path.join(ROOT, "annzarro", "THIRD_PARTY_LICENSES")
    with open(os.path.join(lic_dir, "plotly-bundled.txt"), encoding="utf-8") as f:
        text = f.read()
    for package in ("@plotly/d3 ", "d3-format ", "earcut ", "gl-mat4 ", "gl-scatter3d ", "regl-scatter2d ",
                    "weak-map ", "ieee754 ", "polybooljs "):
        assert f"\n{package}" in text, package
    for dropped in ("topojson-client ", "geojson-vt ", "supercluster ", "pbf ", "@mapbox/vector-tile ",
                    "d3-geo ", "tslib "):
        assert f"\n{dropped}" not in text, dropped
    with open(os.path.join(ROOT, "scripts", "vendor-assets.json")) as f:
        plotly = [c for c in json.load(f)["components"] if c["name"] == "Plotly.js"][0]
    assert "all MIT except" not in plotly["notes"]
    for spdx in ("ISC", "BSD-3-Clause", "BSD-2-Clause", "Zlib", "Unlicense"):
        assert spdx in plotly["license"]


def _licence_check():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "annzarro_licence_check",
        os.path.join(ROOT, "annzarro", "desktop", "scripts", "licence_check.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_licence_policy():
    lc = _licence_check()
    assert lc.classify("BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0") == "ok"
    assert lc.classify("PSF-2.0") == "ok"
    assert lc.classify("GPL-3.0-or-later WITH GCC-exception-3.1") == "exception"
    assert lc.classify("LGPL-2.1-or-later") == "lgpl"
    assert lc.classify("GPL-3.0-only") == "gpl"
    assert lc.classify("GNU General Public License v3 (GPLv3)") == "gpl"
    assert lc.classify("AGPL-3.0") == "gpl"
    assert lc.classify("") == "unknown"


def _fake_linux_app(tmp_path, extra_server_files=(), inventory=None):
    app = tmp_path / "AnnZarro"
    server = app / "resources" / "server"
    (server / "_internal").mkdir(parents=True)
    (server / "THIRD_PARTY_NOTICES").mkdir()
    (server / "THIRD_PARTY_NOTICES" / "README.txt").write_text("x")
    for name in ("LICENSE.electron.txt", "LICENSES.chromium.html"):
        (app / name).write_text("x")
    (app / "resources" / "LICENSE").write_text("x")
    elf = b"\x7fELF" + b"\0" * 64
    (app / "annzarro-desktop").write_bytes(elf)
    (app / "libffmpeg.so").write_bytes(elf)
    (server / "annzarro-server").write_bytes(elf)
    (server / "_internal" / "libz.so.1").write_bytes(elf)
    for name, data in extra_server_files:
        (server / "_internal" / name).write_bytes(data)
    inventory = inventory or [
        {"component": "zlib", "licence": "Zlib", "shipped": "separate shared library",
         "files": ["_internal/libz.so.1"]}]
    (server / "THIRD_PARTY_NOTICES" / "inventory.json").write_text(json.dumps(inventory))
    return app


def test_licence_check_passes_a_clean_app_and_catches_problems(tmp_path):
    lc = _licence_check()
    plat, rows, failures = lc.check(_fake_linux_app(tmp_path / "ok"))
    assert plat == "linux" and failures == []
    assert any(r[0].startswith("FFmpeg") and r[3] == "lgpl" for r in rows)

    elf = b"\x7fELF" + b"\0" * 64
    # A library nobody listed, one linking GNU Readline, and a GPL component.
    _, _, failures = lc.check(_fake_linux_app(
        tmp_path / "bad",
        extra_server_files=[("libmystery.so", elf),
                            ("readline.cpython-311-x86_64-linux-gnu.so",
                             elf + b"libreadline.so.8\0")],
        inventory=[{"component": "zlib", "licence": "Zlib", "shipped": "separate shared library",
                    "files": ["_internal/libz.so.1",
                              "_internal/readline.cpython-311-x86_64-linux-gnu.so"]},
                   {"component": "evil", "licence": "GPL-3.0-only", "shipped": "x", "files": []}]))
    text = "\n".join(failures)
    assert "libmystery.so (ELF) is not in the inventory" in text
    assert "refers to libreadline.so" in text
    assert "evil: licence 'GPL-3.0-only' is gpl" in text

    # A missing Chromium notice fails too.
    app = _fake_linux_app(tmp_path / "nonotice")
    (app / "LICENSES.chromium.html").unlink()
    _, _, failures = lc.check(app)
    assert any("LICENSES.chromium.html" in f for f in failures)


def test_static_lgpl_is_accepted_only_in_the_electron_executable(tmp_path, monkeypatch):
    """Operator decision 2026-10-07: Chromium's statically linked LGPL
    WebKit/Blink code is accepted in the Electron executable, nowhere else."""
    lc = _licence_check()
    _, rows, failures = lc.check(_fake_linux_app(tmp_path / "ok"))
    assert failures == []
    row = [r for r in rows if r[0] == "Electron / Chromium (app executable)"][0]
    assert row[3] == lc.LGPL_STATIC_VERDICT

    # The same licence on any other binary fails.
    app = _fake_linux_app(tmp_path / "other")
    (app / "chrome_crashpad_handler").write_bytes(b"\x7fELF" + b"\0" * 64)
    table = [("chrome_crashpad_handler", "Crashpad", lc.CHROMIUM, "separate executable")] + \
        [e for e in lc.ELECTRON if e[0] != "chrome_crashpad_handler"]
    monkeypatch.setattr(lc, "ELECTRON", table)
    _, _, failures = lc.check(app)
    assert any("Crashpad" in f and "not a separate shared library" in f for f in failures)


def test_window_frame_is_wired_into_the_app():
    """No native title bar on macOS and Windows: the frame options, the preload's flag and the page's
    stylesheet must all ship (annzarro/tests/js/desktop-frame.test.mjs and
    annzarro/tests/browser/test_desktop_frame.py test their behaviour)."""
    with open(os.path.join(ELECTRON, "package.json")) as f:
        assert "window-chrome.js" in json.load(f)["build"]["files"]
    with open(os.path.join(ELECTRON, "main.js")) as f:
        main = f.read()
    assert "...chrome.frameOptions(process.platform" in main
    assert "additionalArguments: chrome.frameArguments(process.platform)" in main
    with open(os.path.join(ELECTRON, "preload.js")) as f:
        preload = f.read()
    assert "data-desktop-frame" in preload and "--annzarro-frame=" in preload
    with open(os.path.join(ROOT, "templates", "index.html")) as f:
        assert "css/desktop-frame.css" in f.read()
    for page in ("loading.html", "error.html"):  # the window must be movable while these show
        with open(os.path.join(ELECTRON, page)) as f:
            assert "-webkit-app-region: drag" in f.read(), page


def test_the_start_and_error_screens_do_not_say_server():
    """What a user reads while the app starts or fails (design-091-desktop-words.md): no "server", "host", "upload" or "remote". The
    technical details stay: the Troubleshooting item that names the log's `server:` lines, the details block, and the log lines."""
    banned = re.compile(r"\b(servers?|upload\w*|host(ed|s)?|remote)\b", re.I)
    for page in ("loading.html", "error.html"):
        with open(os.path.join(ELECTRON, page), encoding="utf-8") as f:
            html = f.read()
        html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
        html = re.sub(r"<li>(?:(?!</li>).)*?\"server:\"(?:(?!</li>).)*?</li>", " ", html, flags=re.S)   # the log's technical lines
        text = re.sub(r"<[^>]+>", " ", html)
        assert not banned.search(text), (page, banned.search(text).group(0))
    with open(os.path.join(ELECTRON, "error.html"), encoding="utf-8") as f:
        script = "\n".join(re.findall(r"<script>(.*?)</script>", f.read(), flags=re.S))
    for line in script.splitlines():
        if "alert(" in line:
            assert not banned.search(line), line
    with open(os.path.join(ELECTRON, "main.js"), encoding="utf-8") as f:
        for number, line in enumerate(f, 1):
            if re.search(r"new Error\(|showErrorScreen\(|\btext (=|\+=)", line) and "log." not in line:
                assert not banned.search(line), f"main.js:{number}: {line.strip()}"


def test_dataset_types_are_declared_and_wired_into_the_app():
    """.h5ad is a document type with a file association on every platform;
    .zarr is a folder type on macOS (an imported UTI that conforms to
    public.folder, not a package, so Finder keeps showing stores as folders
    while Open With and the Dock icon accept them). The open-file event, argv
    and the preload's drop and dialog API must ship and be wired
    (annzarro/tests/js/desktop-dataset-open.test.mjs tests the decisions)."""
    with open(os.path.join(ELECTRON, "package.json")) as f:
        build = json.load(f)["build"]
    for name in ("dataset-open.js", "dataset-open-logic.js"):
        assert name in build["files"]
        assert os.path.exists(os.path.join(ELECTRON, name))
    [h5ad] = [a for a in build["fileAssociations"] if a["ext"] == "h5ad"]
    assert h5ad["role"] == "Viewer" and h5ad["name"] and h5ad["mimeType"]
    info = build["mac"]["extendInfo"]
    [doc, h5ad_doc] = info["CFBundleDocumentTypes"]
    assert doc["CFBundleTypeRole"] == "Viewer"
    assert doc["LSTypeIsPackage"] is False
    [uti, h5ad_uti] = info["UTImportedTypeDeclarations"]
    assert uti["UTTypeConformsTo"] == ["public.folder"]
    assert uti["UTTypeTagSpecification"]["public.filename-extension"] == ["zarr"]
    assert doc["LSItemContentTypes"] == [uti["UTTypeIdentifier"]]
    # Finder draws the icon of a declared type; for a bare extension it puts the app icon on a page.
    assert h5ad_uti["UTTypeConformsTo"] == ["public.data"]
    assert h5ad_uti["UTTypeTagSpecification"]["public.filename-extension"] == ["h5ad"]
    assert h5ad_doc["LSItemContentTypes"] == [h5ad_uti["UTTypeIdentifier"]]
    assert h5ad_doc["CFBundleTypeRole"] == "Viewer"
    assert h5ad_doc["CFBundleTypeIconFile"] == h5ad_uti["UTTypeIconFile"] == "icon.icns"
    assert "UTExportedTypeDeclarations" not in info  # the type is not ours to own

    with open(os.path.join(ELECTRON, "main.js")) as f:
        main = f.read()
    for needle in ("app.on('open-file'", "logic.argvPaths(argv, process.defaultApp)",
                   "handleFromWindow('app:openDataset'", "handleFromWindow('app:dropPaths'", "handleFromWindow('app:datasetOpened'"):
        assert needle in main, needle
    with open(os.path.join(ELECTRON, "preload.js")) as f:
        preload = f.read()
    for needle in ("webUtils.getPathForFile", "openDatasetDialog", "onMenuOpenDataset", "app:dropPaths", "datasetOpened", "showMenu"):
        assert needle in preload, needle


def test_every_module_the_app_requires_ships():
    """A module main.js (or one it requires) loads by a relative path, and the preload script of a window, must be in
    build.files, or the packaged app fails while a source checkout works."""
    import re
    with open(os.path.join(ELECTRON, "package.json")) as f:
        entries = json.load(f)["build"]["files"]
    # an entry may be {from, to, filter}: it ships the files its filter names, into the app's root when `to` is "."
    files = {p for p in entries if isinstance(p, str)} | {n for p in entries if isinstance(p, dict) and p.get("to") == "." for n in p["filter"]}
    pending, seen = ["main.js"], set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        assert name in files, f"{name} is required but not in build.files"
        if not name.endswith(".js"):
            continue                    # a data file (contract.json) has no requires; it comes from static/js/agents, not from this directory
        with open(os.path.join(ELECTRON, name)) as f:
            source = f.read()
        for rel in re.findall(r"require\('\./([\w.-]+)'\)", source):
            pending.append(rel if "." in rel else rel + ".js")
        pending += re.findall(r"preload: path\.join\(__dirname, '([\w.-]+)'\)", source)
    assert {"preload.js", "settings-preload.js"} <= seen, "the preload scripts of the windows are found"


def test_licence_check_knows_the_zope_public_licence():
    """waitress (the server since 0.6.2) is ZPL 2.1: permissive, as its wheel metadata spells it."""
    lc = _licence_check()
    for spelling in ("ZPL 2.1", "ZPL-2.1", "Zope Public License (ZPL) Version 2.1"):
        assert lc.classify(spelling) == "ok", spelling
