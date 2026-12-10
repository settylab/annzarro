"""Finding a Chrome, Chromium or Edge on this computer.

Nothing is downloaded and nothing is started: this only looks. Order, first hit wins:

1. ``--browser PATH`` or the ``ANNZARRO_BROWSER`` variable (a path that does not exist is an error, not a
   reason to look elsewhere);
2. a browser that is installed: app bundles on macOS, the programs on ``PATH`` on Linux, the ``App Paths``
   registry keys and Program Files on Windows;
3. Playwright's Chromium, if a copy is in its cache (found by listing the directory; Playwright is not imported).
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable, Dict, List, Mapping, Optional

__all__ = ["BrowserInfo", "BrowserError", "NoBrowserError", "find_browser", "installed_candidates",
           "playwright_candidates", "no_browser_message", "browser_version"]

#: Chrome or Edge older than this lacks something the export uses (the new headless mode, flat sessions).
MIN_MAJOR_VERSION = 120


class BrowserError(RuntimeError):
    """The browser asked for cannot be used."""


class NoBrowserError(BrowserError):
    """No usable browser was found; the message says what to do."""


@dataclass(frozen=True)
class BrowserInfo:
    """A browser that can be launched.

    Attributes:
        path: The executable.
        source: ``"--browser"``, ``"ANNZARRO_BROWSER"``, ``"installed"`` or ``"playwright"``.
        name: What it is, for messages (``"Google Chrome"``).
    """

    path: str
    source: str
    name: str = ""


def no_browser_message() -> str:
    return ("no Chrome, Chromium or Edge was found on this computer.\n"
            "  Install one of them, or point to one with --browser PATH (or ANNZARRO_BROWSER), or get a private "
            "copy with:\n"
            "      pip install 'annzarro[export]' && python -m playwright install chromium")


def _is_program(path: str) -> bool:
    return os.path.isfile(path) and os.access(path, os.X_OK)


# --- installed browsers ----------------------------------------------------

_MAC_APPS = [
    ("Google Chrome", "Google Chrome.app/Contents/MacOS/Google Chrome"),
    ("Chromium", "Chromium.app/Contents/MacOS/Chromium"),
    ("Microsoft Edge", "Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
    ("Brave", "Brave Browser.app/Contents/MacOS/Brave Browser"),
]
_LINUX_NAMES = [
    ("Google Chrome", "google-chrome"), ("Google Chrome", "google-chrome-stable"),
    ("Chromium", "chromium"), ("Chromium", "chromium-browser"),
    ("Microsoft Edge", "microsoft-edge"), ("Microsoft Edge", "microsoft-edge-stable"),
    ("Brave", "brave-browser"), ("Chrome headless shell", "chrome-headless-shell"),
]
_WINDOWS_PROGRAMS = [
    ("Google Chrome", "chrome.exe", r"Google\Chrome\Application\chrome.exe"),
    ("Microsoft Edge", "msedge.exe", r"Microsoft\Edge\Application\msedge.exe"),
    ("Brave", "brave.exe", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
]


def _windows_registry(exe: str) -> Optional[str]:
    """The ``App Paths`` default value of ``exe`` (HKLM, then HKCU), or None."""
    try:
        import winreg
    except ImportError:
        return None
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths" + "\\" + exe
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, key) as handle:
                value, _ = winreg.QueryValueEx(handle, "")
                if value:
                    return str(value)
        except OSError:
            continue
    return None


def installed_candidates(platform: str = sys.platform, env: Optional[Mapping[str, str]] = None,
                         exists: Callable[[str], bool] = _is_program,
                         which: Callable[[str], Optional[str]] = shutil.which,
                         registry: Callable[[str], Optional[str]] = _windows_registry) -> List[BrowserInfo]:
    """Installed browsers in order of preference (the same program is listed once)."""
    env = os.environ if env is None else env
    found: List[BrowserInfo] = []
    seen = set()

    def add(name: str, path: Optional[str]) -> None:
        if path and path not in seen and exists(path):
            seen.add(path)
            found.append(BrowserInfo(path, "installed", name))

    if platform == "darwin":
        home = env.get("HOME") or os.path.expanduser("~")
        for root in ("/Applications", os.path.join(home, "Applications")):
            for name, relative in _MAC_APPS:
                add(name, os.path.join(root, relative))
    elif platform.startswith("win"):
        roots = [env.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        for name, exe, relative in _WINDOWS_PROGRAMS:
            add(name, registry(exe))
            for root in roots:
                if root:
                    add(name, os.path.join(root, relative))
    else:
        for name, program in _LINUX_NAMES:
            add(name, which(program))
    return found


# --- Playwright's copy -----------------------------------------------------

def _playwright_cache_dirs(platform: str, env: Mapping[str, str]) -> List[str]:
    override = env.get("PLAYWRIGHT_BROWSERS_PATH")
    if override and override != "0":
        return [override]
    home = env.get("HOME") or env.get("USERPROFILE") or os.path.expanduser("~")
    if platform == "darwin":
        return [os.path.join(home, "Library", "Caches", "ms-playwright")]
    if platform.startswith("win"):
        local = env.get("LOCALAPPDATA") or os.path.join(home, "AppData", "Local")
        return [os.path.join(local, "ms-playwright")]
    return [os.path.join(env.get("XDG_CACHE_HOME") or os.path.join(home, ".cache"), "ms-playwright")]


#: Where Playwright puts the program inside ``chromium_headless_shell-N`` and ``chromium-N``.
_PLAYWRIGHT_PROGRAMS = {
    "darwin": [
        ("chromium_headless_shell", "chrome-headless-shell-mac-*/chrome-headless-shell"),
        ("chromium", "chrome-mac*/*.app/Contents/MacOS/*"),
    ],
    "win": [
        ("chromium_headless_shell", r"chrome-headless-shell-win*\chrome-headless-shell.exe"),
        ("chromium", r"chrome-win*\chrome.exe"),
    ],
    "linux": [
        ("chromium_headless_shell", "chrome-headless-shell-linux*/chrome-headless-shell"),
        ("chromium", "chrome-linux*/chrome"),
    ],
}


def playwright_candidates(platform: str = sys.platform, env: Optional[Mapping[str, str]] = None,
                          exists: Callable[[str], bool] = _is_program) -> List[BrowserInfo]:
    """The Chromium copies in Playwright's cache, newest first.

    The headless shell is listed before the full Chromium: it is what Playwright itself draws with, so
    figures made through it are the reference.
    """
    env = os.environ if env is None else env
    kind = "darwin" if platform == "darwin" else "win" if platform.startswith("win") else "linux"
    found: List[BrowserInfo] = []
    for cache in _playwright_cache_dirs(platform, env):
        for prefix, pattern in _PLAYWRIGHT_PROGRAMS[kind]:
            revisions = []
            for path in glob.glob(os.path.join(glob.escape(cache), prefix + "-*")):
                match = re.fullmatch(re.escape(prefix) + r"-(\d+)", os.path.basename(path))
                if match and os.path.exists(os.path.join(path, "INSTALLATION_COMPLETE")):
                    revisions.append((int(match.group(1)), path))
            for _, path in sorted(revisions, reverse=True):
                for program in sorted(glob.glob(os.path.join(glob.escape(path), pattern))):
                    if exists(program) and "crashpad" not in program.lower() and "helper" not in program.lower():
                        found.append(BrowserInfo(program, "playwright",
                                                 "Playwright's Chromium" if prefix == "chromium"
                                                 else "Playwright's Chromium (headless shell)"))
                        break
    return found


# --- choosing --------------------------------------------------------------

def find_browser(explicit: Optional[str] = None, *, platform: str = sys.platform,
                 env: Optional[Mapping[str, str]] = None, exists: Callable[[str], bool] = _is_program,
                 which: Callable[[str], Optional[str]] = shutil.which,
                 registry: Callable[[str], Optional[str]] = _windows_registry) -> Optional[BrowserInfo]:
    """The browser to use, or None when there is none. Nothing is launched.

    Args:
        explicit: ``--browser PATH``.
        env: The environment (default ``os.environ``); ``ANNZARRO_BROWSER`` is read from it.

    Raises:
        BrowserError: ``explicit`` or ``ANNZARRO_BROWSER`` names something that is not a program.
    """
    env = os.environ if env is None else env
    for source, value in (("--browser", explicit), ("ANNZARRO_BROWSER", env.get("ANNZARRO_BROWSER"))):
        if value:
            path = os.path.expanduser(value)
            if not exists(path):
                raise BrowserError(f"{source} {value}: not a program that can be run")
            return BrowserInfo(path, source, os.path.basename(path))
    installed = installed_candidates(platform, env, exists, which, registry)
    if installed:
        return installed[0]
    cached = playwright_candidates(platform, env, exists)
    return cached[0] if cached else None


def browser_version(info: BrowserInfo, timeout: float = 15) -> Optional[str]:
    """The product string from ``--version`` (``Google Chrome 131.0.6778.86``), or None.

    Not used for the check at launch: on Windows ``chrome.exe --version`` prints nothing, so the version is
    read from ``Browser.getVersion`` after the browser has started.
    """
    try:
        out = subprocess.run([info.path, "--version"], capture_output=True, text=True, timeout=timeout,
                             stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    text = out.stdout.strip().splitlines()
    return text[0].strip() if text else None


def major_version(product: Optional[str]) -> Optional[int]:
    """``131`` from ``Chrome/131.0.6778.86``, ``HeadlessChrome/131...`` or ``Google Chrome 131.0...``."""
    match = re.search(r"(?:/|\s)(\d+)\.\d+\.\d+\.\d+", product or "")
    return int(match.group(1)) if match else None


def check_version(product: Optional[str], minimum: int = MIN_MAJOR_VERSION) -> None:
    """Refuse a browser older than ``minimum`` (a product string that cannot be read passes)."""
    major = major_version(product)
    if major is not None and major < minimum:
        raise BrowserError(f"{product} is too old: annzarro export needs Chrome or Edge {minimum} or newer")
