"""Python as it is on Windows, in what AnnZarro uses of it: the calls and modules it lacks there are taken away, and modes do nothing.

Every process with this folder on its ``PYTHONPATH`` starts so. It shows that nothing calls what is not there, and nothing else about Windows:
``os.name`` stays ``posix``, and no path, lock, access list or shell is Windows's."""
import os
import sys

import asyncio, concurrent.futures.process, getpass, logging.handlers, multiprocessing.popen_spawn_posix, multiprocessing.resource_tracker  # noqa: E401,F401
import multiprocessing.util, pathlib, platform, shutil, signal, socket, ssl, subprocess, tempfile, uuid, webbrowser  # noqa: E401,F401
import flask, numpy, psutil, waitress, werkzeug.serving, zarr  # noqa: E401,F401  they and the ones above look for these calls themselves

for name in ("fcntl", "pwd", "grp", "resource"):
    sys.modules[name] = None
for name in ("getuid", "geteuid", "getgid", "getegid", "O_NOFOLLOW", "O_CLOEXEC", "O_NONBLOCK", "O_DIRECTORY", "fchmod", "chown", "fchown", "getpgid",
             "killpg", "setsid", "uname", "fork"):
    if hasattr(os, name):
        delattr(os, name)
del signal.SIGKILL, signal.SIGHUP, psutil.Process.uids
shutil._use_fd_functions = False
_open, _mkdir = os.open, os.mkdir
os.umask(0)
os.open = lambda path, flags, mode=0o777, **more: _open(path, flags, 0o666, **more)
os.mkdir = lambda path, mode=0o777, **more: _mkdir(path, 0o777, **more)
os.chmod = lambda *args, **more: None
