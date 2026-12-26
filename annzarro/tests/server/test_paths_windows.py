r"""Paths of a Windows server in the texts for an agent and for the page: a folder is the same in either case, with ``/`` or ``\`` or both, and in the
long form (``\\?\``). The rules of ``ntpath`` on a volume written down in ``test_access_windows``, so this runs everywhere."""
import json
import pathlib
import types

import pytest

from annzarro.server import access, confinement, path_display
from annzarro.server.agent import datasets, render_linkage
from annzarro.tests.server.test_access_windows import Volume
from annzarro.tests.server.test_path_display_json import LONG as LONG_TEXTS
from annzarro.tests.server.test_path_display_json import holds_to_the_length

DRIVE, SHARE = "C:\\lab\\Data", "\\\\server\\share\\Data"
LONG = {DRIVE: "\\\\?\\C:\\lab\\Data", SHARE: "\\\\?\\UNC\\server\\share\\Data"}
DATA = pytest.mark.parametrize("data", [DRIVE, SHARE], ids=["drive", "share"])
SPELLINGS = {
    "own": lambda path, data: path,
    "slashes": lambda path, data: path.replace("\\", "/"),
    "mixed-at-the-data-folder": lambda path, data: data + path[len(data):].replace("\\", "/"),
    "mixed-above-the-data-folder": lambda path, data: data.replace("\\", "/") + path[len(data):],
    "mixed-inside": lambda path, data: path.replace("lab\\", "lab/").replace("share\\", "share/"),
    "small": lambda path, data: path[:len(data)].lower() + path[len(data):],
    "small-drive-or-server": lambda path, data: path[:4].lower() + path[4:],
    "capitals": lambda path, data: path[:len(data)].upper() + path[len(data):],
    "small-with-slashes": lambda path, data: (path[:len(data)].lower() + path[len(data):]).replace("\\", "/"),
    "long-form": lambda path, data: LONG[data] + path[len(data):],
    "long-form-small": lambda path, data: LONG[data].lower() + path[len(data):],
    "doubled": lambda path, data: path.replace("\\", "\\\\"),
}
SPELLED = pytest.mark.parametrize("spelled", SPELLINGS.values(), ids=SPELLINGS)


@pytest.fixture
def windows(monkeypatch):
    """``windows(data, restricted)``: ``(cut for the agent, cut for the page)`` on a server whose data directory is ``data``. The user, when restricted,
    was granted ``private_study\\Pub`` in it."""
    def made(data, restricted, granted="private_study\\Pub", **more):
        whole, data = data, data.rstrip("\\")            # the drive "C:\\" ends in its separator
        volume = Volume([f"{data}\\a.zarr", f"{data}\\private_study\\Pub\\x.zarr", f"{data}2\\z.zarr"])
        for module in (access, confinement, path_display, datasets):
            monkeypatch.setattr(module, "os", volume.os())
        monkeypatch.setattr(confinement, "allowed_roots", confinement.configured_roots)
        config = {"data_dir": whole, **more}
        grants = access.Grants([access._resolve({"kind": "dir", "path": f"{data}\\{granted}"}, [whole], None)])
        assert [g["active"] for g in grants.all] == [True]
        monkeypatch.setattr(access, "grants_of", lambda user, config=None: grants)
        monkeypatch.setattr(datasets, "restricted", lambda user: restricted)
        monkeypatch.setattr(path_display, "current_app", types.SimpleNamespace(config=config))
        given = f"{data}\\private_study\\Pub\\x.zarr" if restricted else f"{data}\\a.zarr"
        return datasets.path_cut(config, "bob", {"datasets": [given]}), path_display.hider("bob")
    access._names.clear()
    yield made
    access._names.clear()


def alike(text):
    return text.replace("\\\\", "/").replace("\\", "/")


@DATA
@SPELLED
def test_an_agent_is_told_a_path_from_the_data_folder_down(windows, data, spelled):
    agent, _ = windows(data, restricted=False)
    path = spelled(f"{data}\\sub\\b.zarr", data)
    assert alike(agent(f"cannot open '{path}': no such file")) == "cannot open 'sub/b.zarr': no such file"
    path = spelled(f"{data}\\a.zarr", data)
    assert agent(f"cannot open {path}.") == "cannot open a.zarr."            # the dataset it was given: by its name


@DATA
@SPELLED
def test_a_restricted_users_agent_and_page_are_told_no_folder_above_the_grant(windows, data, spelled):
    for cut in windows(data, restricted=True):
        path = spelled(f"{data}\\private_study\\Pub\\y.zarr", data)
        assert alike(cut(f"cannot open '{path}': no such file")) == "cannot open 'Pub/y.zarr': no such file"
        path = spelled(f"{data}\\sub\\b.zarr", data)
        assert alike(cut(f"cannot open '{path}': no such file")) == "cannot open 'sub/b.zarr': no such file"


@DATA
@SPELLED
def test_a_reply_in_json_stays_json(windows, data, spelled):
    _, page = windows(data, restricted=True)
    path = spelled(f"{data}\\private_study\\Pub\\y.zarr", data)
    inner = json.dumps({"path": path, "said": f'no "{path}"\n'})
    told = json.loads(page(json.dumps({"a": path, "inner": inner})))
    assert alike(told["a"]) == "Pub/y.zarr"
    inner = json.loads(told["inner"])
    assert alike(inner["path"]) == "Pub/y.zarr" and alike(inner["said"]) == 'no "Pub/y.zarr"\n'


@pytest.mark.parametrize("restricted", [True, False], ids=["restricted", "unrestricted"])
def test_the_name_zarr_gives_a_store(windows, restricted):
    """Zarr writes ``file://C:/lab/...`` by itself, whatever the server's own spelling."""
    store = pytest.importorskip("zarr", minversion="3").storage.LocalStore("x")
    store.root = pathlib.PureWindowsPath(f"{DRIVE}\\private_study\\Pub\\y.zarr")
    assert str(store) == "file://C:/lab/Data/private_study/Pub/y.zarr"
    agent, page = windows(DRIVE, restricted)
    if restricted:
        assert agent(f"No array in {store!r}") == page(f"No array in {store!r}") == "No array in LocalStore('file://Pub/y.zarr')"
    else:
        assert agent(f"No array in {store!r}") == "No array in LocalStore('file://private_study/Pub/y.zarr')"
    assert "lab" not in agent(store.root.as_uri())


@DATA
def test_a_neighbour_of_the_data_folder_is_not_taken_for_it(windows, data):
    for restricted in (True, False):
        for cut in windows(data, restricted)[:1 + restricted]:
            for path in (f"{data}2\\z.zarr", f"{data.lower()}2/z.zarr", f"{data}.bak/z", f"x{data}\\z" if data == DRIVE else f"{data}-2\\z"):
                assert cut(f"no {path}") == f"no {path}"


@DATA
def test_an_agent_is_told_a_dataset_beside_its_own_by_its_whole_name(windows, data):
    agent, _ = windows(data, restricted=False)
    assert agent(f"{data}/a.zarr.bak {data.lower()}\\a.zarr2") == "a.zarr.bak a.zarr2"


def test_a_name_with_letters_beyond_ascii(windows):
    data = "C:\\Lab M\u00fcller\\Data"
    agent, page = windows(data, restricted=True)
    for path in ("c:/lab m\u00dcller/DATA/private_study/Pub/y.zarr", "C:\\LAB M\u00dcLLER\\Data/private_study\\Pub/y.zarr"):
        assert alike(agent(path)) == "Pub/y.zarr"
        assert alike(json.loads(page(json.dumps({"a": path})))["a"]) == "Pub/y.zarr"
    assert page("/data?p=c%3A%2Flab%20m%C3%BCller%2FDATA%2Fprivate_study%2FPub%2Fy.zarr") == "/data?p=Pub%2Fy.zarr"


@pytest.mark.parametrize("path", ["C:\\LAB M\u00dcLLER INSTITUT\\D\\sub\\b.zarr", "c:/lab m\u00fcller institut/d/sub/b.zarr"])
def test_the_longest_folder_name_in_the_other_case_beyond_ascii(windows, path):
    agent, page = windows("C:\\Lab M\u00fcller Institut\\D", restricted=True, granted="p\\Pub")
    assert alike(agent(path)) == alike(page(path)) == "sub/b.zarr"
    for ascii_only in (True, False):
        assert alike(json.loads(page(json.dumps({"a": path}, ensure_ascii=ascii_only)))["a"]) == "sub/b.zarr"


@pytest.mark.parametrize("data, more", [("C:\\", {}), ("D:\\own", {"allowed_dirs": ["C:\\"]})], ids=["data", "allowed"])
def test_a_whole_drive_takes_no_letter_from_a_text(windows, data, more):
    agent, page = windows(data, restricted=True, **more)
    for text in ("a, b, c: d/e", "c:", "C:", "cluster C: 12 of 3/4", "c:G1 100%", 'the column "c:" of a/b'):
        assert agent(text) == page(text) == text
        reply = {"c:": text, "columns": ["c:", "a/b"]}
        assert json.loads(page(json.dumps(reply))) == reply
    for cut in (agent, page):
        for path in ("C:\\lab\\b.zarr", "c:/lab/b.zarr", "file:///C:/lab/b.zarr"):
            assert "c:" not in cut(f"no {path} here").lower(), path


RUNS = {**LONG_TEXTS, "slashes": lambda n: "/" * n + " /srv/data/x", "encoded": lambda n: "%5C" * (n // 3) + " /srv/data/x"}


@DATA
@pytest.mark.parametrize("kind", RUNS)
def test_the_time_grows_with_the_length_of_the_text_not_with_its_square(windows, data, kind):
    """As in ``test_path_display_json``. A restricted user's agent: its rules and the page's, one after the other."""
    cut, _ = windows(data, restricted=True)

    def text(n):
        return RUNS[kind](n).replace("/srv/data", data.replace("\\", "/")) + " share private_study Data"

    holds_to_the_length(cut, text, 2000)        # chosen: a shorter start than there, so a slow pattern is found soon


@pytest.mark.parametrize("data", ["C:\\", "C:\\Data"])
def test_a_data_folder_at_the_top_of_a_drive_tells_only_the_last_name(windows, data):
    """As on other systems: what lies below such a folder is still the server's layout."""
    agent, _ = windows("D:\\own", restricted=False, allowed_dirs=[data])
    for path in (f"{data}\\lab\\secret.zarr", f"{data.lower()}/lab/secret.zarr", f"{data}/lab\\secret.zarr"):
        told = agent(f"no {path} here".replace("C:\\\\", "C:\\"))
        assert told == "no secret.zarr here"


@pytest.mark.parametrize("folder", ["Data", "Lab M\u00fcller", "it's"], ids=["plain", "beyond-ascii", "a-quote"])
def test_the_lines_that_make_a_plot_again_name_the_dataset_alone(windows, monkeypatch, folder):
    agent, _ = windows(f"C:\\lab\\{folder}", restricted=False)
    monkeypatch.setattr(render_linkage, "os", datasets.os, raising=False)
    lines = render_linkage.snippet({"dataset": f"C:\\lab\\{folder}\\a.zarr", "set_name": "story"}, "cell-plot-a", "png")
    assert lines["cli"] == "annzarro export a.zarr --from cell-plot-a.png"
    assert 'export_panels("a.zarr", "story.json"' in lines["python"]
    assert {key: agent(line) for key, line in lines.items()} == lines
