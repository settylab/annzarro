r"""Grants of local folders and datasets in the spellings of Windows: which reach a granted folder, and which stay refused.

The first part runs everywhere, on a volume written down here (:class:`Volume`) and the path rules of ``ntpath``. The second part
uses real folders; the CI job on Windows runs it there.

Two spellings cannot be told for sure from the path, and stay refused although they may name the granted folder: a local folder
through a share (``\\localhost\C$\data``), and a server's or share's name in another case than the grant's.
"""
import ntpath
import os
import types

import pytest

from annzarro.server import access, confinement, path_display
from annzarro.server.auth import AuthManager
from annzarro.server.core import create_app
from annzarro.tests.server.rich_store import make_rich_store

PASSWORD = "pw-for-tests"
PREFIX = "\\\\?\\"


# --- a volume written down here ---------------------------------------------------------

class Volume:
    """Folders of a Windows computer: names in any case, links, the ``\\\\?\\`` form. ``resolves=False`` is a drive whose real
    paths Windows does not tell (some network drives): ``realpath`` then gives a path as it was typed."""

    def __init__(self, folders, links=None, resolves=True):
        self.links, self.resolves = dict(links or {}), resolves
        self.folders = set()
        for folder in [*folders, *self.links]:
            while folder not in self.folders:
                self.folders.add(folder)
                folder = ntpath.dirname(folder)

    def names(self, folder):
        return sorted(ntpath.basename(f) for f in self.folders if ntpath.dirname(f) == folder != f)

    def find(self, path):
        """``(the path on disk, whether it is there)``; what is not there stays as typed."""
        prefixed = path.startswith(PREFIX)
        path = self.absolute(path)
        if prefixed:
            path = "\\\\" + path[8:] if path[4:8].upper() == "UNC\\" else path[4:]
        drive, rest = ntpath.splitdrive(path)
        roots = {f for f in self.folders if ntpath.dirname(f) == f}
        here = next((r for r in roots if r.rstrip("\\").lower() == drive.lower()), None)
        if here is None:
            return path, False
        if drive.startswith("\\\\"):
            shown = drive + "\\"            # Windows gives the name of a server back as it was typed
        else:
            shown = here
        parts = [p for p in rest.split("\\") if p]
        for at, part in enumerate(parts):
            part = part if prefixed else part.rstrip(". ")
            name = next((n for n in self.names(here) if n.lower() == part.lower()), None)
            if name is None:
                return ntpath.join(shown, *parts[at:]), False
            here, shown = ntpath.join(here, name), ntpath.join(shown, name)
            if here in self.links:
                return self.find(ntpath.join(self.links[here], *parts[at + 1:]))
        return shown, True

    def absolute(self, path):
        return ntpath.normpath(path if ntpath.isabs(path) else ntpath.join("C:\\work", path))

    def realpath(self, path):
        if not self.resolves:
            return self.absolute(path)
        found = self.find(path)[0]
        if not path.startswith(PREFIX):
            return found
        return PREFIX + ("UNC" + found[1:] if found.startswith("\\\\") else found)

    def listdir(self, path):
        found, there = self.find(path)
        if not there:
            raise FileNotFoundError(path)
        return self.names(found)

    def samefile(self, a, b):
        (a, a_there), (b, b_there) = self.find(a), self.find(b)
        if not (a_there and b_there):
            raise FileNotFoundError(a, b)
        return a.lower() == b.lower()

    def os(self):
        there = lambda path: self.find(path)[1]             # noqa: E731
        path = types.SimpleNamespace(**{**vars(ntpath), "realpath": self.realpath, "abspath": self.absolute, "samefile": self.samefile,
                                        "exists": there, "lexists": there, "isdir": there, "expanduser": lambda p: p})
        return types.SimpleNamespace(**{**vars(os), "path": path, "sep": "\\", "listdir": self.listdir})


LOCAL = ["C:\\data\\Pub\\a.zarr", "C:\\data\\Pub2\\b.zarr", "C:\\data\\solo.zarr", "C:\\data\\other.zarr", "C:\\elsewhere\\z.zarr",
         "C:\\work\\data\\Pub", "C:\\data2\\c.zarr", "D:\\data\\Pub\\a.zarr"]
SHARE = ["\\\\server\\share\\data\\Pub\\a.zarr", "\\\\server\\share\\data\\Pub2\\b.zarr", "\\\\server\\other\\data\\Pub\\a.zarr",
         "\\\\second\\share\\data\\Pub\\a.zarr"]


@pytest.fixture
def ask(monkeypatch):
    """``ask(volume, data directory, grants)``: whether the user with these grants may read a path."""
    def made(volume, data, *granted):
        for module in (access, confinement, path_display):
            monkeypatch.setattr(module, "os", volume.os())
        config = {"data_dir": data}
        monkeypatch.setattr(confinement, "allowed_roots", confinement.configured_roots)
        grants = access.Grants([access._resolve({"kind": "dir", "path": path}, confinement.allowed_roots(config), None) for path in granted])
        monkeypatch.setattr(access, "grants_of", lambda user, config=None: grants)
        monkeypatch.setattr(access, "is_restricted", lambda user, config=None: True)
        monkeypatch.setattr(access, "_is_admin", lambda user: False)
        return types.SimpleNamespace(reads=lambda path: access.may_read("bob", path), grants=grants, config=config)
    access._names.clear()
    yield made
    access._names.clear()


@pytest.mark.parametrize("resolves", [True, False], ids=["real-paths-told", "paths-as-typed"])
@pytest.mark.parametrize("data, folders", [("C:\\data", LOCAL), ("\\\\server\\share\\data", SHARE)], ids=["drive", "share"])
def test_a_granted_folder_is_read_and_its_neighbours_are_not(ask, data, folders, resolves):
    bob = ask(Volume(folders, resolves=resolves), data, f"{data}\\Pub")
    assert [g["reason"] for g in bob.grants.all] == [None]
    assert [g["real"] for g in bob.grants.active()] == [f"{data}\\Pub"]
    for path in (f"{data}\\Pub", f"{data}\\Pub\\a.zarr", f"{data}\\PUB\\A.zarr", f"{data}\\pub\\a.ZARR", f"{data}/Pub/a.zarr",
                 f"{data}\\Pub2\\..\\Pub\\a.zarr"):
        assert bob.reads(path), path
    for path in (data, f"{data}\\Pub2", f"{data}\\Pub2\\b.zarr", f"{data}\\PUB2\\B.zarr", f"{data}\\Pub\\..\\Pub2\\b.zarr", f"{data}\\Pub\\.."):
        assert not bob.reads(path), path


@pytest.mark.parametrize("data, folders", [("C:\\data", LOCAL), ("\\\\server\\share\\data", SHARE)], ids=["drive", "share"])
def test_without_a_grant_no_spelling_is_read(ask, data, folders):
    bob = ask(Volume(folders), data)
    long = PREFIX + (data if data[1] == ":" else "UNC" + data[1:])
    for start in (data, data.upper(), data.lower(), data.replace("\\", "/"), long):
        assert not bob.reads(f"{start}\\Pub\\a.zarr"), start


def test_the_letter_of_the_drive_may_be_in_either_case(ask):
    for data, granted in (("c:\\data", "C:\\data\\Pub"), ("C:\\data", "c:\\data\\pub"), ("c:\\DATA", "c:\\data\\Pub")):
        bob = ask(Volume(LOCAL), data, granted)
        assert bob.reads("c:\\data\\Pub\\a.zarr") and bob.reads("C:\\data\\Pub\\a.zarr"), (data, granted)
        assert not bob.reads("c:\\data\\Pub2\\b.zarr") and not bob.reads("c:\\data\\solo.zarr"), (data, granted)


@pytest.mark.parametrize("path", ["C:\\data2\\c.zarr", "C:\\data2", "D:\\data\\Pub\\a.zarr", "d:\\data\\Pub", "C:data\\Pub\\a.zarr", "C:data", "\\\\localhost\\C$\\data\\Pub\\a.zarr",
                                  "\\\\?\\Volume{0}\\data\\Pub\\a.zarr", "\\\\.\\C:\\data\\Pub\\a.zarr", "\\\\?\\D:\\data\\Pub\\a.zarr"])
def test_another_drive_and_a_form_that_is_not_the_folder_for_sure_are_refused(ask, path):
    r"""``C:data`` is a folder below the drive's current folder. The share ``C$`` may be this drive: that is not to be told here."""
    volume = Volume([*LOCAL, "\\\\localhost\\C$\\data\\Pub\\a.zarr"])
    assert not ask(volume, "C:\\data", "C:\\data\\Pub").reads(path)
    grant = access._resolve({"kind": "dir", "path": path}, ["C:\\data"], None)
    assert not grant["active"] and grant["reason"] in ("outside_data_directories", "not_absolute")


@pytest.mark.parametrize("path", ["\\\\server\\other\\data\\Pub\\a.zarr", "\\\\second\\share\\data\\Pub\\a.zarr", "\\\\server\\share\\data\\Pub2",
                                  "C:\\data\\Pub\\a.zarr", "\\\\SERVER\\share\\data\\Pub\\a.zarr", "\\\\server\\SHARE\\data\\Pub\\a.zarr"])
def test_another_share_or_server_is_refused_also_a_name_in_another_case(ask, path):
    """``\\\\SERVER`` is most likely the same server; no folder says how it is spelled, so it is refused."""
    assert not ask(Volume([*SHARE, *LOCAL]), "\\\\server\\share\\data", "\\\\server\\share\\data\\Pub").reads(path)


@pytest.mark.parametrize("data, long, folders", [("C:\\data", "\\\\?\\C:\\data", LOCAL), ("\\\\server\\share\\data", "\\\\?\\UNC\\server\\share\\data", SHARE)],
                         ids=["drive", "share"])
def test_the_long_form_names_the_same_folder(ask, data, long, folders):
    for granted in (data, long):
        bob = ask(Volume(folders), data, f"{granted}\\Pub")
        assert bob.reads(f"{long}\\Pub\\a.zarr") and bob.reads(f"{long}\\PUB\\a.zarr") and bob.reads(f"{data}\\Pub\\a.zarr"), granted
        for path in (long, f"{long}\\Pub2\\b.zarr", f"{long}\\Pub\\..\\Pub2\\b.zarr", f"{long}\\Pub\\missing.zarr"):
            assert not bob.reads(path), (granted, path)         # what is not there cannot be compared


def test_the_long_form_of_a_name_that_only_it_can_reach_is_another_folder(ask):
    """``\\\\?\\C:\\data\\Pub.`` is a folder of its own; without the prefix Windows drops the dot and opens ``Pub``."""
    bob = ask(Volume([*LOCAL, "C:\\data\\Pub.\\secret.zarr"]), "C:\\data", "C:\\data\\Pub")
    assert bob.reads("C:\\data\\Pub.\\a.zarr")
    assert not bob.reads("\\\\?\\C:\\data\\Pub.\\secret.zarr") and not bob.reads("\\\\?\\C:\\data\\Pub.")
    assert not access._resolve({"kind": "dir", "path": "\\\\?\\C:\\data\\Pub."}, ["C:\\data"], None)["active"]


def test_a_link_is_judged_by_where_it_leads(ask):
    volume = Volume(LOCAL, {"C:\\data\\Pub\\out.zarr": "C:\\elsewhere\\z.zarr", "C:\\data\\Pub\\beside.zarr": "C:\\data\\other.zarr",
                            "C:\\data\\in.zarr": "C:\\data\\Pub\\a.zarr", "C:\\data\\away": "C:\\elsewhere"})
    bob = ask(volume, "C:\\data", "C:\\data\\Pub", "C:\\data\\away")
    assert [g["reason"] for g in bob.grants.all] == [None, "outside_data_directories"]
    assert bob.reads("C:\\data\\in.zarr")
    for path in ("C:\\data\\Pub\\out.zarr", "C:\\data\\PUB\\OUT.zarr", "\\\\?\\C:\\data\\Pub\\out.zarr", "C:\\data\\Pub\\beside.zarr", "C:\\data\\away\\z.zarr"):
        assert not bob.reads(path), path


@pytest.mark.parametrize("root, path, shown", [("D:\\", "D:\\data\\Pub\\a.zarr", "D:\\data\\Pub\\a.zarr"),
                                               ("\\\\server\\share", "\\\\server\\share\\data\\Pub", "share\\data\\Pub")], ids=["drive", "share"])
def test_a_whole_drive_or_share_can_be_the_granted_folder(ask, root, path, shown):
    bob = ask(Volume([*LOCAL, *SHARE]), root, root)
    assert bob.reads(root) and bob.reads(path) and access.display_path("bob", path) == shown
    assert not bob.reads("C:\\data\\Pub") and not bob.reads("\\\\server\\other\\data\\Pub")


def test_a_dataset_is_shown_from_the_granted_folder_down(ask):
    """Also for a folder right on the drive: ``C:`` alone would be the drive's current folder."""
    for granted, shown in (("C:\\data\\Pub", "Pub\\a.zarr"), ("C:\\data", "data\\Pub\\a.zarr")):
        ask(Volume(LOCAL), "C:\\data", granted)
        assert access.display_path("bob", "C:\\data\\Pub\\a.zarr") == shown
        assert path_display.resolve("bob", shown) == "C:\\data\\Pub\\a.zarr"


def test_an_admin_can_only_grant_what_is_in_the_data_directory(ask):
    config = ask(Volume(LOCAL, {"C:\\data\\away": "C:\\elsewhere"}), "C:\\data").config
    assert access.normalise_grant(config, "dir", "c:\\data\\pub") == ("dir", "c:\\data\\pub")
    assert access.normalise_grant(config, "store", "C:\\data\\solo.zarr") == ("store", "C:\\data\\solo.zarr")
    for path in ("C:\\data2", "D:\\data\\Pub", "C:\\elsewhere", "C:\\data\\..\\elsewhere", "C:\\data\\away", "C:data", "C:\\"):
        with pytest.raises(access.GrantError) as refused:
            access.normalise_grant(config, "dir", path)
        assert refused.value.reason in ("outside_data_roots", "not_found"), path


# --- real folders -----------------------------------------------------------------------

def link(target, at):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(at))        # needs no right of its own, unlike a symbolic link
    else:
        os.symlink(target, at)


def serve(tmp, data):
    manager = AuthManager(user_file=str(tmp / "users.json"))
    for name in ("alice", "bob", "eve"):
        manager.add_user(name, PASSWORD, is_admin=name == "alice")
    app = create_app({"TESTING": True, "host": "127.0.0.1", "data_dir": str(data), "log_file": str(tmp / "t.log"), "auth_enabled": True,
                      "user_file": str(tmp / "users.json"), "state_dir": str(tmp / "state"), "secret_key": "test-only-secret"})
    for user in ("bob", "eve"):
        access.set_restricted(app.config, user, True)
    return app


@pytest.fixture
def real(tmp_path):
    """data/{Pub/{a.zarr, out -> elsewhere}, Pub2/b.zarr, solo.zarr, other.zarr} beside elsewhere/z.zarr; bob gets Pub and solo.zarr, eve nothing."""
    data = tmp_path / "data"
    for name in ("Pub/a.zarr", "Pub2/b.zarr", "solo.zarr", "other.zarr"):
        make_rich_store(data / name)
    make_rich_store(tmp_path / "elsewhere" / "z.zarr")
    link(tmp_path / "elsewhere", data / "Pub" / "out")
    app = serve(tmp_path, data)
    access.add_grant(app.config, "bob", "dir", str(data / "Pub"), actor="alice")
    access.add_grant(app.config, "bob", "store", str(data / "solo.zarr"), actor="alice")

    def reads(user, path):
        with app.test_request_context("/"):
            return access.may_read(user, str(path))
    return types.SimpleNamespace(app=app, data=data, tmp=tmp_path, reads=reads)


def test_a_grant_of_a_real_folder_and_of_a_real_dataset_is_accepted(real):
    with real.app.test_request_context("/"):
        assert [(g["active"], g["reason"]) for g in access.grants_of("bob").all] == [(True, None)] * 2
    for name in ("Pub", "Pub/a.zarr", "solo.zarr", "Pub2/../Pub/a.zarr"):
        assert real.reads("bob", real.data / name) and not real.reads("eve", real.data / name), name
    for name in ("", "Pub2", "Pub2/b.zarr", "other.zarr", "Pub/../other.zarr", "../elsewhere/z.zarr"):
        assert not real.reads("bob", os.path.join(real.data, name)), name


def test_the_server_answers_for_the_granted_datasets_only(real):
    for user, granted in (("bob", 200), ("eve", 404)):
        client = real.app.test_client()
        assert client.post("/login", data={"username": user, "password": PASSWORD}).status_code == 302
        for name, status in (("Pub/a.zarr", granted), ("solo.zarr", granted), ("Pub2/b.zarr", 404), ("other.zarr", 404), ("Pub/out/z.zarr", 404)):
            reply = client.get("/api/v1/data/obs", query_string={"dataset_path": str(real.data / name)})
            assert reply.status_code == status, (user, name)
        listed = {entry["name"] for entry in client.get("/api/v1/datasets").get_json()}
        assert listed == ({"a.zarr", "solo.zarr"} if user == "bob" else set())


def test_upper_and_lower_case_follow_the_real_folder(real):
    for change in (str.upper, str.lower, str.swapcase):
        same = change(str(real.data / "Pub" / "a.zarr"))
        assert os.name != "nt" or os.path.exists(same)
        assert real.reads("bob", same) == os.path.exists(same), same
        for name in ("Pub2/b.zarr", "other.zarr"):
            assert not real.reads("bob", change(str(real.data / name))), name
        assert not real.reads("eve", same), same


def test_a_real_link_to_the_outside_is_refused(real):
    assert os.path.exists(real.data / "Pub" / "out" / "z.zarr")
    for path in ("Pub/out", "Pub/out/z.zarr"):
        assert not real.reads("bob", real.data / path), path
    with pytest.raises(access.GrantError) as refused:
        access.add_grant(real.app.config, "eve", "dir", str(real.data / "Pub" / "out"), actor="alice")
    assert refused.value.reason == "outside_data_roots"


@pytest.mark.skipif(os.name != "nt", reason="asks Windows itself")
def test_the_real_long_form_is_the_granted_folder_and_no_other(real):
    long = PREFIX + os.path.realpath(real.data)
    for path in (f"{long}\\Pub", f"{long}\\Pub\\a.zarr", f"{long}\\PUB\\A.ZARR"):
        assert os.path.exists(path) and real.reads("bob", path) and not real.reads("eve", path), path
    for path in (long, f"{long}\\Pub2\\b.zarr", f"{long}\\other.zarr", f"{long}\\Pub\\out\\z.zarr"):
        assert os.path.exists(path) and not real.reads("bob", path), path


@pytest.mark.skipif(os.name != "nt", reason="asks Windows itself")
def test_a_real_share_is_a_place_of_its_own(real, tmp_path_factory):
    """The data directory on a share: granted there. The same folder by its drive's share is not told apart for sure: refused."""
    drive, rest = os.path.splitdrive(os.path.realpath(real.data))
    share = f"\\\\localhost\\{drive[0]}${rest}"
    if not os.path.isdir(share):
        pytest.skip(f"this computer does not open its own drive as a share ({drive[0]}$)")
    assert not real.reads("bob", f"{share}\\Pub\\a.zarr") and not real.reads("bob", f"{share}\\other.zarr")
    app = serve(tmp_path_factory.mktemp("share"), share)
    access.add_grant(app.config, "bob", "dir", f"{share}\\Pub", actor="alice")
    with app.test_request_context("/"):
        assert access.may_read("bob", f"{share}\\Pub\\a.zarr") and access.may_read("bob", f"{share}\\PUB\\a.zarr")
        for path in (share, f"{share}\\Pub2\\b.zarr", f"{share}\\other.zarr", f"{share}\\Pub\\out\\z.zarr"):
            assert not access.may_read("bob", path), path
        assert not access.may_read("eve", f"{share}\\Pub\\a.zarr")
