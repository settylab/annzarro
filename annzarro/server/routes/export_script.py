"""``POST /api/<version>/export/python``: the Python file that makes one plot again (:mod:`annzarro.headless.script`).

The page sends the view of the plot, as its figures carry it; the server adds the version and, where the requester may
be shown it, the path of the dataset. Nothing is stored and nothing is run.

THE PATH is in the file only on a server that this user alone reaches: the desktop app or a server of one's own on this
computer, without sign-in, or with sign-in where :func:`annzarro.server.one_person.alone` can tell that it is one person.
Not through a proxy, and never for a restricted user. Where visitors may connect agents, only the page that holds the owner
token is the owner's: a visitor is served the same routes.

``POST /api/<version>/export/plain-python`` writes the short matplotlib file of a Cell Plot or Gene Plot (:mod:`annzarro.headless.plain`)
from the view and what the page drew. A share guest is refused. That file always names the dataset: the path where the rule
above gives it, else the file's name alone.
"""
import os

from flask import current_app, has_request_context, jsonify, request

from annzarro import __version__
from annzarro.core import dataset_info, get_reader
from annzarro.core.remote import is_remote_path
from annzarro.headless import plain, script
from annzarro.headless.errors import InputError
from annzarro.server import access, forwarded, one_person, path_display, request_body, site
from annzarro.server.agent import owner
from annzarro.server.policy import agents
from annzarro.server.routes import data_routes

#: What a request may set of the export, beside the view and the plot.
SETTINGS = ("width", "height", "scale", "background")


def path_shown(dataset):
    """``(path, web_address)`` for the file: the path of ``dataset`` where the requester may be shown it, else None."""
    if not dataset:
        return None, False
    if is_remote_path(dataset) or "://" in dataset:
        return None, True
    if not has_request_context():
        return None, False
    config = current_app.config
    if config.get("auth_enabled"):
        one_person.notice()         # its before_request runs only where agent connections are on: a proxy shows here too
    if forwarded.came_through_proxy(request) or access.is_restricted_requester():
        return None, False
    if agents.visitors_on(config) and not owner.token_valid(config, request.headers.get(owner.HEADER)):
        return None, False
    if site.is_hosted(config) and not (config.get("auth_enabled") and one_person.alone(config)):
        return None, False
    return os.path.abspath(os.path.expanduser(dataset)), False


def register_export_script_routes(app, api_version):
    @app.route(f"/api/{api_version}/export/python", methods=["POST"])
    @access.gate("dataset", guest=True)
    def export_python_file():
        dataset = request.args.get("dataset_path")
        if dataset:
            try:
                get_reader(dataset)    # a missing store answers before the body is looked at, as on every route
            except Exception as exc:
                return data_routes._reader_error_response(exc, dataset)
        body = request_body.json_object()
        view, panel = body.get("view"), body.get("panel")
        if not dataset or not isinstance(view, dict) or not isinstance(panel, str):
            return jsonify({"error": "dataset_path, view and panel are required", "reason": "bad_request"}), 400
        path, web = path_shown(dataset)
        try:
            text = script.export_script(view, panel, dataset=path, web_address=web,
                                        **{name: body.get(name) for name in SETTINGS})
        except (InputError, TypeError, ValueError, AttributeError, RecursionError):
            return jsonify({"error": "This plot's settings cannot be written as Python.", "reason": "bad_request"}), 400
        # the file is made of what this request sent (the path only where paths are shown): nothing in it is cut
        return jsonify({"script": path_display.own(text), "name": f"{panel}.py"})

    @app.route(f"/api/{api_version}/export/plain-python", methods=["POST"])
    @access.gate("dataset")     # not for who came by a share link: the file holds names and counts the picture may not show
    def export_plain_python():
        dataset = request.args.get("dataset_path")
        if dataset:
            try:
                get_reader(dataset)
            except Exception as exc:
                return data_routes._reader_error_response(exc, dataset)
        body = request_body.json_object()
        view, panel, drawn = body.get("view"), body.get("panel"), body.get("drawn")
        if not dataset or not isinstance(view, dict) or not isinstance(panel, str) or not isinstance(drawn, dict):
            return jsonify({"error": "dataset_path, view, panel and drawn are required", "reason": "bad_request"}), 400
        path, web = path_shown(dataset)
        if web:     # the script opens a folder or a file; refused before anything is read
            return jsonify({"error": "No plain Python for this plot: this dataset is read from a web address.", "reason": "no_plain_python"}), 422
        try:
            structure = dataset_info.read_info(dataset, parts=("structure",), remote=is_remote_path(dataset))["structure"]
        except dataset_info.InfoError as exc:
            return data_routes._reader_error_response(exc, dataset)
        try:
            text = plain.plain_script(view, panel, drawn, structure=structure,
                                      dataset=path or os.path.basename(dataset.rstrip("/\\")),
                                      hdf5=dataset.endswith(".h5ad"), version=__version__)
            note = plain.sample_note(view, structure["n_obs"]) if panel.startswith(("cell-plot", "cell-gene", "cell-count")) else ""
            if not path:
                note = f"The script holds the dataset's name alone: put its path in the line DATASET. {note}".strip()
        except plain.NoPlainScript as exc:
            return jsonify({"error": f"No plain Python for this plot: {exc}.", "reason": "no_plain_python"}), 422
        except (InputError, KeyError, TypeError, ValueError, AttributeError, StopIteration, OverflowError, RecursionError):
            return jsonify({"error": "This plot's settings cannot be written as Python.", "reason": "bad_request"}), 400
        return jsonify({"script": path_display.own(text), "name": f"{panel}_plain.py", "note": note})
