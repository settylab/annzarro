"""Where the panel set of an export comes from (annzarro/headless/sources.py): no browser, no server."""
import http.server
import json
import os
import shutil
import socket
import threading

import pytest

from annzarro.core import dataset_panel_sets as ps
from annzarro.export import encode_view_payload
from annzarro.headless import sources
from annzarro.headless.errors import ExportError, InputError

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(os.path.dirname(HERE), "data", "fixture_small.zarr")

UMAP = {"x": {"type": "obsm", "key": "X_umap", "column": "0"}, "y": {"type": "obsm", "key": "X_umap", "column": "1"}}


def view(title="A"):
    return {"v": 1, "constants": {}, "layout": {"v": 1, "controlState": {}, "hierarchy": [
        {"type": "tile", "id": "cell-plot-1"}], "panelConfigs": {"cell-plot-1": {"id": "cell-plot-1", "title": title, **UMAP}}}}


def document(name="Figure 2", title="A"):
    return {"name": name, "dataset": "/secret/path.zarr", "view": view(title)}


@pytest.fixture
def dataset(tmp_path):
    path = tmp_path / "bm.zarr"
    shutil.copytree(FIXTURE, path)
    ps.save_set(str(path), "Figure 2", document("Figure 2"), default=True)
    ps.save_set(str(path), "Overview", document("Overview", "O"))
    ps.save_set(str(path), "overview lower", document("overview lower"))
    return str(path)


@pytest.fixture
def bare(tmp_path):
    path = tmp_path / "bare.zarr"
    shutil.copytree(FIXTURE, path)
    return str(path)


# --- the dataset's own sets ---------------------------------------------------

def test_no_spec_is_the_datasets_default_set(dataset):
    got = sources.resolve_panel_set(None, dataset)
    assert got.kind == "dataset" and got.name == "Figure 2"
    assert got.label == 'panel set "Figure 2" from the default of the dataset'
    assert "dataset" not in got.document, "the path a stored set names is dropped"


def test_no_spec_and_no_default_lists_the_sets_in_the_error(dataset):
    ps.save_set(dataset, "Figure 2", document("Figure 2"), overwrite=True, default=False)
    with pytest.raises(InputError) as raised:
        sources.resolve_panel_set(None, dataset)
    assert "no default panel set" in str(raised.value) and "'Overview'" in str(raised.value)


def test_no_spec_and_no_sets_at_all_says_so(bare):
    with pytest.raises(InputError, match="stores no panel sets"):
        sources.resolve_panel_set(None, bare)


@pytest.mark.parametrize("wanted,name", [("Overview", "Overview"), ("figure-2", "Figure 2"), ("figure 2", "Figure 2"),
                                         ("OVERVIEW LOWER", "overview lower")])
def test_a_name_is_matched_by_key_then_name_then_name_ignoring_case(dataset, wanted, name):
    key_of = {s["name"]: s["key"] for s in sources.list_panel_sets(dataset)}
    got = sources.resolve_panel_set(wanted if wanted != "figure-2" else key_of["Figure 2"], dataset)
    assert got.name == name and got.kind == "dataset"


def test_a_name_matching_two_sets_only_ignoring_case_is_ambiguous_and_lists_both():
    # keys are case-insensitive slugs here, but a set another tool wrote can have two keys and names that differ in case
    sets = [{"key": "a1", "name": "Overview"}, {"key": "a2", "name": "OVERVIEW"}, {"key": "a3", "name": "Other"}]
    assert sources._match(sets, "Overview") == "a1"        # an exact name wins over the case-insensitive match
    with pytest.raises(InputError) as raised:
        sources._match(sets, "overview")
    assert "names 2 panel sets" in str(raised.value) and "'a1'" in str(raised.value) and "'a2'" in str(raised.value)


def test_an_unknown_name_is_an_input_error_that_lists_what_exists(dataset):
    with pytest.raises(InputError) as raised:
        sources.resolve_panel_set("Nope", dataset)
    text = str(raised.value)
    assert "no panel set called 'Nope'" in text and "'Figure 2'" in text and "[default]" in text


def test_dataset_prefix_forces_the_stored_set_over_a_file_of_the_same_name(dataset, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "Overview").write_text(json.dumps(document("From the file")))
    assert sources.resolve_panel_set("Overview", dataset).name == "From the file"
    forced = sources.resolve_panel_set("dataset:Overview", dataset)
    assert forced.kind == "dataset" and forced.name == "Overview"
    again = sources.resolve_panel_set("file:Overview", dataset)
    assert again.kind == "file" and again.name == "From the file"


def test_a_file_that_hides_a_stored_set_says_so(dataset, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "Overview").write_text(json.dumps(document("From the file")))
    got = sources.resolve_panel_set("Overview", dataset)
    assert any("dataset:Overview" in note for note in got.notes)


def test_listing_the_sets_marks_the_default(dataset):
    listed = {s["name"]: s for s in sources.list_panel_sets(dataset)}
    assert listed["Figure 2"]["default"] is True and listed["Overview"]["default"] is False
    assert listed["Figure 2"]["open"] == 1 and listed["Figure 2"]["total"] == 1


def test_a_dataset_that_does_not_exist_is_an_input_error(tmp_path):
    with pytest.raises(InputError, match="no such dataset"):
        sources.resolve_panel_set(None, str(tmp_path / "gone.zarr"))


# --- a link -------------------------------------------------------------------

def test_a_link_with_a_view_is_decoded_locally_and_no_socket_is_opened(dataset, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a socket was opened for a link with a view")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    link = f"https://example.org/?dataset_path=other.zarr#view={encode_view_payload(view('L'))}"
    got = sources.resolve_panel_set(link, dataset)
    assert got.kind == "link" and got.document["view"]["layout"]["panelConfigs"]["cell-plot-1"]["title"] == "L"
    assert any("other.zarr" in n for n in got.notes), "the dataset the link names is ignored, and the note says so"


@pytest.mark.parametrize("make", [lambda p: "?dataset_path=x#view=" + p, lambda p: "#view=" + p,
                                  lambda p: "https://h/?view=" + p])
def test_other_spellings_of_a_link_are_links(dataset, make):
    assert sources.resolve_panel_set(make(encode_view_payload(view())), dataset).kind == "link"


def test_a_link_without_a_readable_view_is_an_input_error(dataset):
    with pytest.raises(ExportError):
        sources.resolve_panel_set("https://h/?x=1#view=z1.!!!notbase64", dataset)


# --- an address ---------------------------------------------------------------

class Server:
    """A local HTTP server with canned answers by path."""

    def __init__(self, routes):
        outer = self
        self.hits = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                outer.hits.append(self.path)
                status, headers, body = routes.get(self.path, (404, {}, b"no"))
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, value)
                if body is not None:
                    self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body or b"")

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


@pytest.fixture
def web():
    made = []

    def make(routes):
        made.append(Server(routes))
        return made[-1]

    yield make
    for s in made:
        s.close()


def test_an_address_without_a_view_is_fetched_and_cleaned(dataset, web):
    body = json.dumps({**document("Remote"), "datasetAbs": "/etc", "owner": "x"}).encode()
    server = web({"/set.json": (200, {"Content-Type": "application/json"}, body)})
    got = sources.resolve_panel_set(server.url + "/set.json", dataset)
    assert got.kind == "url" and got.name == "Remote"
    assert set(got.document) <= set(ps.SET_KEYS), "an untrusted set keeps only the whitelisted keys"
    assert "dataset" not in got.document and server.hits == ["/set.json"]


def test_an_address_that_is_a_page_gets_the_share_link_advice(dataset, web):
    server = web({"/p": (200, {"Content-Type": "text/html"}, b"<html>hi</html>")})
    with pytest.raises(InputError, match="a page, not a panel set; copy the share link"):
        sources.resolve_panel_set(server.url + "/p", dataset)


def test_an_address_larger_than_the_limit_is_refused(dataset, web):
    big = b'{"name":"x","view":{},"pad":"' + b"a" * (sources.MAX_URL_BYTES + 10) + b'"}'
    server = web({"/big": (200, {"Content-Type": "application/json"}, big)})
    with pytest.raises(InputError, match="KB"):
        sources.resolve_panel_set(server.url + "/big", dataset)


@pytest.mark.parametrize("body", [b"[1,2]", b"not json", b'{"hello": 1}'])
def test_an_address_that_is_not_a_panel_set_object_is_refused(dataset, web, body):
    server = web({"/x": (200, {"Content-Type": "application/json"}, body)})
    with pytest.raises(InputError):
        sources.resolve_panel_set(server.url + "/x", dataset)


def test_a_redirect_to_a_file_or_plain_http_is_not_followed(dataset, web):
    server = web({"/a": (302, {"Location": "file:///etc/passwd"}, b""),
                  "/b": (302, {"Location": "http://127.0.0.1:1/x"}, b"")})
    with pytest.raises(InputError, match="302"):
        sources.resolve_panel_set(server.url + "/a", dataset)
    with pytest.raises(InputError, match="not an https address"):
        sources.resolve_panel_set(server.url + "/b", dataset)


def test_a_missing_address_is_an_input_error_with_the_status(dataset, web):
    server = web({})
    with pytest.raises(InputError, match="404"):
        sources.resolve_panel_set(server.url + "/nothing", dataset)


# --- a file -------------------------------------------------------------------

def test_a_panel_set_file_is_read_and_not_cleaned_because_it_is_the_users_own(dataset, tmp_path):
    path = tmp_path / "set.json"
    path.write_text(json.dumps({**document("Mine"), "extraKey": 1}))
    got = sources.resolve_panel_set(str(path), dataset)
    assert got.kind == "file" and got.name == "Mine" and got.document["extraKey"] == 1


def test_a_set_from_before_v040_is_accepted_not_refused(dataset, tmp_path):
    path = tmp_path / "old.json"
    old = {"name": "Old", "dataset": "x.zarr", "panelConfigs": {"cell-plot-1": {"id": "cell-plot-1", "type": "cell-plot",
                                                                              "title": "T", "config": {}}}}
    path.write_text(json.dumps(old))
    got = sources.resolve_panel_set(str(path), dataset)
    assert got.document == old


def test_a_recipe_saved_as_json_gives_its_set_its_panel_and_its_export_settings(dataset, tmp_path):
    path = tmp_path / "recipe.json"
    path.write_text(json.dumps({"panel_set": document("R"), "panel": "cell-plot-1", "annzarro_version": "0.4.1",
                                "export": {"width": 800}}))
    got = sources.resolve_panel_set(str(path), dataset)
    assert (got.name, got.panel, got.version, got.export) == ("R", "cell-plot-1", "0.4.1", {"width": 800})


@pytest.mark.parametrize("content,match", [("[1]", "not a panel set"), ("{}", "no view and no panels"),
                                           ("nope", "not a panel set \\(JSON\\)")])
def test_a_file_that_is_not_a_panel_set_is_an_input_error(dataset, tmp_path, content, match):
    path = tmp_path / "bad.json"
    path.write_text(content)
    with pytest.raises(InputError, match=match):
        sources.resolve_panel_set(str(path), dataset)


def test_a_path_that_is_not_there_says_no_such_file(dataset, tmp_path):
    with pytest.raises(InputError, match="no such file"):
        sources.resolve_panel_set(str(tmp_path / "nowhere.json"), dataset)
    with pytest.raises(InputError, match="no such file"):
        sources.resolve_panel_set("file:" + str(tmp_path / "nowhere.json"), dataset)


def test_a_dict_is_the_document_itself(dataset):
    got = sources.resolve_panel_set(document("Direct"), dataset)
    assert got.name == "Direct" and got.document["view"]["layout"]


def test_a_figures_recipe_is_the_fifth_source(dataset, tmp_path, monkeypatch):
    recipe = {"panel_set": document("From figure"), "panel": "cell-plot-1", "annzarro_version": "0.9.0"}
    monkeypatch.setattr(sources, "read_recipe", lambda path: recipe)
    got = sources.resolve_panel_set(None, dataset, from_figure="fig.png")
    assert (got.kind, got.name, got.panel, got.version) == ("figure", "From figure", "cell-plot-1", "0.9.0")
