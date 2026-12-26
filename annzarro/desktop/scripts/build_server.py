#!/usr/bin/env python3
"""Freeze the AnnZarro server for the desktop app.

Creates a clean virtual environment, installs this checkout into it as a
wheel (so the frontend, vendored libraries and configuration defaults land
where an installed annzarro has them) together with PyInstaller, and freezes
``annzarro/desktop/server/annzarro-server.spec`` into
``annzarro/desktop/electron/server/annzarro-server/``, which electron-builder
then ships as a resource.

Run it with the Python the server should be frozen with (the one CI uses is in
``.github/workflows/build.yml``); the result runs only on the platform and
architecture it was built on. That Python's OpenSSL must be 3.5 or later: agents
and AnnZarro agree on a post-quantum key exchange only from there.

    python annzarro/desktop/scripts/build_server.py
"""

import argparse
import json
import os
import platform
import shutil
import ssl
import subprocess
import sys
import venv
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import notices  # noqa: E402  (annzarro/desktop/scripts/notices.py)

REPO = Path(__file__).resolve().parents[3]
DESKTOP = REPO / "annzarro" / "desktop"
SPEC = DESKTOP / "server" / "annzarro-server.spec"
BUILD = DESKTOP / "build"
DIST = DESKTOP / "electron" / "server"
NAME = "annzarro-server"
OLDEST_OPENSSL = (3, 5)
PINS = Path(__file__).with_name("app-pins.txt")


def openssl_problem(version, text):
    """Why a Python with this OpenSSL (``ssl.OPENSSL_VERSION_INFO``, ``ssl.OPENSSL_VERSION``) does not build the app, or None."""
    if tuple(version[:2]) >= OLDEST_OPENSSL and text.startswith("OpenSSL "):
        return None
    return (f"this Python has {text}, and the app needs OpenSSL {'.'.join(map(str, OLDEST_OPENSSL))} or later: without it the connections "
            "of agents have no post-quantum key exchange. Build with the Python that .github/workflows/build.yml names.")


def requirements(system=sys.platform, machine=platform.machine()):
    """What goes into the build environment. Release 48 of cryptography is the last one with a wheel for Intel Macs."""
    intel_mac = system == "darwin" and machine == "x86_64"
    return [str(REPO), "pyinstaller>=6.10", *(["cryptography>=48,<49"] if intel_mac else [])]


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def venv_python(path: Path) -> Path:
    return path / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def strip_debug_symbols(root: Path):
    """Remove debug sections from the Linux bundle's shared objects.

    The manylinux wheels and setup-python's libpython ship with debug info
    (numcodecs' extensions alone are 34 MB, 3 MB on macOS). Libraries that
    auditwheel rewrote with patchelf (the ``*.libs`` directories, and
    extensions whose RPATH points there) are left alone: strip corrupts them
    ("ELF load command address/offset not page-aligned"), which is why
    PyInstaller's own strip option stays off.
    """
    saved = 0
    for path in root.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        if not (".so" in path.suffixes or path.name.startswith("libpython")):
            continue
        if any(part.endswith(".libs") for part in path.relative_to(root).parts):
            continue
        dyn = subprocess.run(["readelf", "-d", str(path)], capture_output=True, text=True).stdout
        if ".libs" in dyn and ("RPATH" in dyn or "RUNPATH" in dyn):
            continue
        before = path.stat().st_size
        if subprocess.run(["strip", "--strip-debug", str(path)]).returncode == 0:
            saved += before - path.stat().st_size
    print(f"Stripped debug symbols: {saved / 1048576:.1f} MB")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--reuse-venv", action="store_true",
                        help="Keep an existing build environment instead of recreating it")
    args = parser.parse_args(argv)
    problem = openssl_problem(ssl.OPENSSL_VERSION_INFO, ssl.OPENSSL_VERSION)
    if problem:
        sys.exit(f"error: {problem}")

    env_dir = BUILD / "server-venv"
    if env_dir.exists() and not args.reuse_venv:
        shutil.rmtree(env_dir)
    if not env_dir.exists():
        # Symlinks as `python -m venv` makes them: a copied interpreter cannot
        # find its libpython on some macOS builds.
        venv.create(env_dir, with_pip=True, symlinks=os.name != "nt")
    py = venv_python(env_dir)
    run([py, "-m", "pip", "install", "--upgrade", "pip"])
    run([py, "-m", "pip", "install", "--no-deps", "--require-hashes", "-r", PINS])          # first: what follows keeps a version that fits
    # Not editable: the frozen server must see the installed layout. cryptography only as its wheel: built here it would link this
    # machine's OpenSSL, and the notices would be wrong.
    run([py, "-m", "pip", "install", "--only-binary", "cryptography", *requirements()])

    out = DIST / NAME
    if out.exists():
        shutil.rmtree(out)
    # Run from the build directory, never the repository root, so PyInstaller
    # analyses the installed annzarro rather than the checkout on sys.path[0].
    BUILD.mkdir(parents=True, exist_ok=True)
    run([py, "-m", "PyInstaller", "--noconfirm", "--clean",
         "--distpath", DIST, "--workpath", BUILD / "pyinstaller", SPEC], cwd=BUILD)

    if sys.platform.startswith("linux"):
        strip_debug_symbols(out)

    # Record exactly what was frozen, next to the binary.
    freeze = subprocess.run([str(py), "-m", "pip", "freeze", "--exclude-editable"],
                            check=True, capture_output=True, text=True).stdout
    (out / "server-requirements.txt").write_text(freeze, encoding="utf-8")

    # Licences of everything frozen in: CPython, each pip distribution, each
    # native library. Fails the build on a library with no known notice or
    # one that must not ship (GNU Readline).
    paths = json.loads(subprocess.run(
        [str(py), "-c", "import json, sys, sysconfig; print(json.dumps("
         "[sysconfig.get_paths()['purelib'], sys.base_prefix, sys.builtin_module_names, "
         "'readline' in sys.builtin_module_names and 'libedit' not in (__import__('readline').__doc__ or '')]))"],
        check=True, capture_output=True, text=True).stdout)
    exe_name = NAME + (".exe" if os.name == "nt" else "")
    inventory = notices.write_notices(out, BUILD / "pyinstaller" / NAME, paths[0], paths[1],
                                      exe_name=exe_name, built_in=paths[2], gnu_readline=paths[3])
    print(f"Third-party notices: {len(inventory)} components in {out / notices.OUT_NAME}")

    exe = out / (NAME + (".exe" if os.name == "nt" else ""))
    if not exe.is_file():
        sys.exit(f"error: PyInstaller did not produce {exe}")
    print(f"Frozen server: {exe}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
