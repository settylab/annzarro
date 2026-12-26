"""
A reply that had a server path cut from it is still the reply it was (path_display.hide).

The cut works on text, and the text is nearly always JSON: whatever stands before or after a path, the result must parse,
and the path must be gone from every value and every key of it.
"""
import json
import time
from urllib.parse import quote, unquote

import pytest

from annzarro.server import path_display
from annzarro.tests.server.rich_store import make_rich_store
from annzarro.tests.server.test_no_server_paths import hosted, login  # noqa: F401  (hosted is a fixture)

ROOTS = {"posix": "/srv/lab/data", "non-ascii": "/srv/ünï côde/data", "windows": "C:\\srv\\new\\data", "share": "\\\\host\\tab\\data"}
BEFORE = {"nothing": "", "word": "see ", "quote": 'say "', "backslash": "a\\", "slash": "file:/", "newline": "one\n", "tab": "one\t",
          "return": "one\r", "dash": "one—", "brace": '{"a":"', "escape written out": "one\\\\n "}
AFTER = {"end": "", "name": "/in.zarr", "word": " is read", "quote": '" ok', "backslash": "\\", "backslash and quote": '\\" ok',
         "slash": "/", "newline": "\nnext", "tab": "\tnext", "dash": "—next", "colon": ": no such file", "stop": ". Next",
         "tag": "<br>", "semicolon": "; next"}
#: how the text travels in the reply, and how a reader gets it back
CARRIED = {
    "value": (lambda text: {"a": [text, 1.5, None]}, lambda doc: doc["a"][0]),
    "key": (lambda text: {text: {"b": True}}, lambda doc: next(iter(doc))),
    "JSON in a string": (lambda text: {"document": json.dumps({"t": text}, ensure_ascii=False)}, lambda doc: json.loads(doc["document"])["t"]),
    "escaped JSON in a string": (lambda text: {"document": json.dumps({text: 1})}, lambda doc: next(iter(json.loads(doc["document"])))),
    "percent-encoded": (lambda text: {"url": "/open?path=" + quote(text, safe="")}, lambda doc: unquote(doc["url"])),
    "percent-encoded but for the slash": (lambda text: {"url": "open?path=" + quote(text, safe="/")}, lambda doc: unquote(doc["url"])),
}


@pytest.fixture
def one_root(monkeypatch):
    def use(root):
        monkeypatch.setattr(path_display, "_grant_rules", lambda user: [])
        monkeypatch.setattr(path_display, "_roots", lambda: [root])
    return use


@pytest.mark.parametrize("carried", CARRIED)
@pytest.mark.parametrize("root", ROOTS)
def test_a_reply_stays_json_and_the_path_is_gone_whatever_stands_beside_it(one_root, root, carried):
    path = ROOTS[root]
    one_root(path)
    wrap, read = CARRIED[carried]
    wrong = []
    for before, lead in BEFORE.items():
        for after, rest in AFTER.items():
            for ascii_only in (True, False):
                hidden = path_display.hide(json.dumps(wrap(lead + path + rest), ensure_ascii=ascii_only), "bob")
                try:
                    got = read(json.loads(hidden))
                except ValueError as error:
                    wrong.append(f"before {before}, after {after}: not JSON ({error}): {hidden}")
                    continue
                if path in got or path.replace("\\", "/") in got:
                    wrong.append(f"before {before}, after {after}: the path is still there: {hidden}")
                elif not got.replace("\\", "").endswith(rest.replace("\\", "").lstrip("/")):
                    wrong.append(f"before {before}, after {after}: the text after the path was changed: {hidden}")
    assert not wrong, f"{len(wrong)} wrong\n" + "\n".join(wrong[:12])


def test_a_name_below_a_windows_folder_keeps_its_first_letter_and_loses_the_separator(one_root):
    one_root(ROOTS["windows"])
    for name in ("new.zarr", "tab.zarr", "in.zarr", "u1.zarr"):
        for sep in ("\\", "/"):
            assert json.loads(path_display.hide(json.dumps([ROOTS["windows"] + sep + name]), "bob")) == [name]


def test_what_is_not_the_path_stays_byte_for_byte(one_root):
    one_root("/srv/data")
    for text in ('{"a":"/srv/database", "b" : "/xx/srv/data/x"}', '["/srv/data.bak","/srv/data-2/x","/srv/data~"]', '{"a":"/srv/data%C3%BC"}',
                 '["/srv/datä"]', "/srv/database and x/srv/data"):
        assert path_display.hide(text, "bob") == text
    # beside a literal that changes, the others keep their spelling, and a number keeps its digits
    kept = '"\\u00fc \\/ a", "ü", 1.50, 1e400, ' + "9" * 5000 + ', NaN,  {"k":"\\ud800"}'
    assert path_display.hide(f'["/srv/data/x", {kept}]', "bob") == f'["x", {kept}]'


def test_a_literal_that_changes_can_still_be_sent(one_root):
    """Half of a surrogate pair is JSON as an escape only; as a character it cannot be written as UTF-8."""
    one_root("/srv/data")
    hidden = path_display.hide('["ü \\ud800 /srv/data/x"]', "bob")
    assert json.loads(hidden) == ["ü \ud800 x"]
    hidden.encode("utf-8")


def test_text_that_is_not_json_loses_the_path_too(one_root):
    one_root("/srv/data")
    samples = {"cannot read /srv/data: no such file": "cannot read : no such file", "<b>/srv/data</b>": "<b></b>",
               'x = {"a": "one\\n/srv/data/b", "c": "/srv/data\\"d"}': 'x = {"a": "one\\nb", "c": "\\"d"}',
               '{"cut off": "/srv/data/x': '{"cut off": "x'}
    for text, want in samples.items():
        assert path_display.hide(text, "bob") == want


def test_the_folder_above_a_grant_goes_whatever_follows_the_grants_name(hosted, tmp_path):  # noqa: F811
    from annzarro.server import access
    folder = tmp_path / "shelf" / "above-the-grant" / "pub"
    make_rich_store(folder / "x.zarr")
    hosted.config["allowed_dirs"] = [str(tmp_path / "shelf")]
    access.add_grant(hosted.config, "bob", "dir", str(folder), actor="alice")
    with hosted.test_request_context():
        wrong = {after: hidden for after, rest in AFTER.items()
                 for hidden in [json.loads(path_display.hide(json.dumps([f'one\n{folder}{rest}']), "bob"))[0]] if hidden != f"one\npub{rest}"}
    assert not wrong, wrong


def test_a_set_whose_text_quotes_the_data_folder_opens_and_downloads(hosted):  # noqa: F811
    carol, bob = login(hosted, "carol"), login(hosted, "bob")
    said = f'the folder "{hosted.data}" is read\n{hosted.data}/in.zarr'
    body = {"name": "carols", "dataset": f"{hosted.data}/in.zarr", "view": {"layout": {}}, "panelConfigs": {"note": {"text": said}}}
    assert carol.post("/api/v1/sessions/save", json=body).status_code == 200
    for route in ("load", "export"):
        raw = bob.get(f"/api/v1/sessions/{route}", query_string={"name": "carols"}).get_data(as_text=True)
        try:
            text = json.loads(raw)["panelConfigs"]["note"]["text"]
        except ValueError as error:
            text = f"not JSON: {error}"
        assert text == 'the folder "" is read\nin.zarr', route


# ---- how long it takes ---------------------------------------------------------------------------------------------------------------

def _nested(length):
    """JSON in a string of JSON, again and again, until ``length`` is reached: each level doubles the backslashes before a quote."""
    text = "a path: /srv/data/x"
    while len(text) < length:
        text = json.dumps([text])
    return text


LONG = {
    "backslashes": lambda n: "\\" * n,
    "backslashes, then a path": lambda n: "\\" * n + " /srv/data/x",
    "a path, then backslashes": lambda n: "/srv/data" + "\\" * n,
    "backslashes in JSON": lambda n: json.dumps(["\\" * (n // 2), "/srv/data/x"]),
    "JSON in JSON": _nested,
    "slashes after a path": lambda n: "/srv/data" + "/" * n,
    "many paths": lambda n: "/srv/data/x " * (n // 12),
    "quotes after a path": lambda n: "/srv/data" + '"' * n,
}


def _seconds(cut, text, rounds=3):
    """The fastest of ``rounds``, in this thread's own computing time: what else the machine does is not in it."""
    took = []
    for _ in range(rounds):
        start = time.thread_time()
        cut(text)
        took.append(time.thread_time() - start)
    return min(took)


def holds_to_the_length(cut, text, n):
    """Four times the text takes ``cut`` about four times as long, sixteen times where the time is quadratic. ``text(n)`` is made longer until it can
    be timed (``floor``), so a slow pattern is found at a short text and a fast one is timed at some 500,000 characters. Where the bound does not hold
    both are timed again, the best of three: a busy machine does not count."""
    floor = 0.1                   # chosen: far above what getting the memory for a long match adds (some 50 ms, once)
    while (took := _seconds(cut, text(n))) < floor and n < 128_000:
        n *= 4
    short, long = text(n), text(4 * n)
    allowed = 8 * max(1, len(long) / len(short) / 4)          # chosen: between 4 and 16 (nested JSON grows in steps of its own)
    longer = float("inf")
    for again in range(3):
        took = min(took, _seconds(cut, short)) if again else took
        longer = min(longer, _seconds(cut, long, rounds=1 if took > 1 else 3))
        grown = longer / max(took, floor)
        if grown < allowed:
            return
    raise AssertionError(f"{len(short)} to {len(long)} characters: {grown:.1f} times as long")


@pytest.mark.parametrize("kind", LONG)
def test_the_time_grows_with_the_length_of_the_text_not_with_its_square(one_root, kind):
    one_root("/srv/data")
    holds_to_the_length(lambda text: path_display.hide(text, "bob"), LONG[kind], 8000)


@pytest.mark.parametrize("text, want", [("\\" * 500_000, "\\" * 500_000), ("\\" * 500_000 + " /srv/data/x", "\\" * 500_000 + " x")],
                         ids=["no path", "a path"])
def test_a_long_run_of_backslashes_is_kept(one_root, text, want):
    one_root("/srv/data")
    assert path_display.hide(text, "bob") == want
