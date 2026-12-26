"""Who can open a file or folder on Windows, where modes say nothing: its owner and its access list, by the account ids (SIDs) in them.

:func:`problem` is what the folders with agents' and AnnZarro's keys are held to. It only looks. What it cannot read counts as open."""
import ctypes
import os
import struct
from typing import NamedTuple, Optional

from annzarro.utils import file_lock

SYSTEM, ADMINISTRATORS, EVERYONE = "S-1-5-18", "S-1-5-32-544", "S-1-1-0"
OWNER_RIGHTS, CREATOR_OWNER = "S-1-3-4", "S-1-3-0"          # the owner, who is looked at; and in a folder's list whoever makes a file there
ALLOW, DENY = 0, 1                                          # the kinds of entry a file's list has; any other counts as not readable
#: the rights to change a file or folder, what is in it, or its list
WRITES = 0x500D0156
_OWNER_AND_LIST = 0x1 | 0x4
#: what PowerShell or cmd would read as something else inside double quotes (PowerShell takes the curly ones for a quote too)
_NOT_IN_QUOTES = set('"$`%\u201c\u201d\u201e')


class Found(NamedTuple):
    what: str
    command: Optional[str] = None       # closes it, in PowerShell or cmd
    readable: bool = True               # False: nothing is known about who can open it


def _sid(data, at) -> str:
    return "-".join(map(str, ("S", data[at], int.from_bytes(data[at + 2:at + 8], "big"), *struct.unpack_from(f"<{data[at + 1]}I", data, at + 8))))


def _parsed(data):
    """``(owner, [(kind, rights, account)])`` of a self-relative security descriptor. Without a list everybody has every right."""
    control, owner, _, _, acl = struct.unpack_from("<2xH4I", data)
    if not control & 0x4 or not acl:
        return _sid(data, owner), [(ALLOW, 0xFFFFFFFF, EVERYONE)]
    entries, at = [], acl + 8
    for _ in range(struct.unpack_from("<H", data, acl + 4)[0]):
        kind, size, rights = struct.unpack_from("<BxHI", data, at)
        if kind not in (ALLOW, DENY):
            raise ValueError(f"an entry of kind {kind}")
        entries.append((kind, rights, _sid(data, at + 8)))
        at += size
    return _sid(data, owner), entries


def _descriptor(path) -> bytes:
    from ctypes import wintypes
    ask = ctypes.WinDLL("advapi32", use_last_error=True).GetFileSecurityW
    ask.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    data = ctypes.create_string_buffer(0x11000)             # a list has 64 KB at most
    if not ask(str(path), _OWNER_AND_LIST, data, len(data), ctypes.byref(wintypes.DWORD())):
        raise ctypes.WinError(ctypes.get_last_error())
    return data.raw


def _me() -> str:
    """The account this process runs as."""
    from ctypes import wintypes
    kernel, advapi = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("advapi32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    token, data = wintypes.HANDLE(), ctypes.create_string_buffer(256)
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x8, ctypes.byref(token)):               # TOKEN_QUERY
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not advapi.GetTokenInformation(token, 1, data, len(data), ctypes.byref(wintypes.DWORD())):   # TokenUser: a pointer into data
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(token)
    return _sid(data.raw, ctypes.c_void_p.from_buffer(data).value - ctypes.addressof(data))


def problem(path, writing=False):
    """None where only this account, Windows itself and administrators can open ``path`` (``writing``: can change it), else what is
    wrong (:class:`Found`). A deny entry is not counted: it can only take away."""
    path = os.path.realpath(path)
    try:
        me = _me()
        owner, entries = _parsed(file_lock.patiently(_descriptor, path))
    except (OSError, ValueError, IndexError, struct.error):
        return Found(f"the access list of {path} cannot be read", readable=False)
    if owner not in (me, SYSTEM, ADMINISTRATORS):
        return Found(f"{path} belongs to another account ({owner})")
    others = sorted({who for kind, rights, who in entries if kind == ALLOW and rights & (WRITES if writing else 0xFFFFFFFF)}
                    - {me, SYSTEM, ADMINISTRATORS, OWNER_RIGHTS, CREATOR_OWNER})
    if not others:
        return None
    what = f"{path} is open to other accounts of this computer ({', '.join(others)})"
    if _NOT_IN_QUOTES & set(path) or path.endswith("\\"):       # a backslash at the end would take the quote with it
        return Found(f"{what}: take that away in its Properties, under Security")
    full = "(OI)(CI)F" if os.path.isdir(path) else "F"
    grants = " ".join(f'"*{who}:{full}"' for who in dict.fromkeys((me, SYSTEM, ADMINISTRATORS)))
    return Found(what, f'icacls "{path}" /inheritance:r /grant:r {grants} /remove:g ' + " ".join(f'"*{who}"' for who in others))
