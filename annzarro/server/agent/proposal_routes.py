"""The page routes of a proposal (M3 contract section 3), all behind ``page_guard``: ``GET proposals/<id>`` and its image,
``POST proposals/<id>/accept | decline | result``. They also feed ``GET state`` (``proposals``) and keep its ETag honest.

Only a page decides. A decision carries the SHA-256 of the document the page compared, the first one wins, and every later one is told
the state it lost to. A proposal of another user is "not found".
"""
from __future__ import annotations

from annzarro.agent import wire
from flask import current_app, g, jsonify, request, send_file

from . import activity, datasets, grants, guard, key_check, levels, proposal_form as form, proposals, renders, state as state_module
from .shape import Route

BASE = wire.API + "/proposals"
MAX_DECISION = 4 * 1024
MAX_ACCEPT = 256 * 1024          # chosen: an accept without a press brings the filters of the page's tables
MAX_RESULT = 512 * 1024              # chosen: 300 panel records


def _config():
    return current_app.config


def _user():
    return g.agent_key


def _refused(code, http, **data):
    reply = jsonify({"error": code, **data})
    reply.status_code = http
    return reply


def _answer(call):
    try:
        return call()
    except proposals.ProposalError as error:
        return _refused(error.code, error.status, **error.data)
    except renders.RenderError as error:
        return _refused(error.code, error.status)


def _body(validate, limit):
    found = validate(guard.body(limit))
    if found is None:
        raise proposals.ProposalError("bad_body", 400)
    return found


def _event(row, text, action, *, unasked=False, **detail):
    about = activity.about(_config(), _user(), text, row["dataset"], agent=row["agent"])
    said = about["text"]
    if unasked and g.get("agent_page"):          # ``record`` names the page only in a sentence that starts with "You "
        said = f"{said.rstrip('.')} (page {g.agent_page})."
    activity.record(_config(), user=_user(), text=said, action=action, dataset=about["dataset"],
                    grant=row["grant"], agent=row["agent"], via="web", address=request.remote_addr,
                    detail={"proposal": row["id"], "sha256": row["sha256"], "mode": row["mode"], "dataset": datasets.audited(row["dataset"]), **detail})


def _row(pid):
    proposals.stop_ended(_config(), _user())
    return proposals.find(proposals.read(_config()), _user(), pid)


def get_one(pid):
    def run():
        row = _row(pid)
        text, findings = proposals.document_of(_config(), pid)
        reply = jsonify(form.public(row, "page", now=proposals.clock(), document=text, findings=findings))
        reply.headers["Cache-Control"] = "no-store"
        return reply
    return _answer(run)


def get_image(pid):
    def run():
        from .render_routes import IMAGE_HEADERS
        row = _row(pid)
        if row["render"] is None:
            raise proposals.ProposalError("not_found", 404)
        drawing = renders.find(renders.read(_config()), _user(), row["render"])
        refused = renders.closed(_config(), drawing)
        if refused is not None:
            raise proposals.ProposalError("not_in_scope", 403, **refused.for_page)
        path, mime = renders.image_path(_config(), drawing, "layout", "png")
        if not path.is_file():
            raise proposals.ProposalError("not_found", 404)
        reply = send_file(str(path), mimetype=mime, conditional=False)
        reply.headers.update(IMAGE_HEADERS)
        return reply
    return _answer(run)


def accept(pid):
    def run():
        upload = _body(form.accept_body, MAX_ACCEPT)
        row = proposals.accept(_config(), _user(), pid, upload["sha256"], upload["page"], auto=upload["auto"], filters=upload["filters"], names_compared=upload["names_compared"],
                               opened=upload["dataset"], here=upload["here"])
        if not upload["auto"]:              # recorded once it is on screen (``put_result``)
            _event(row, 'You added a proposal of "{agent}" for {dataset} to another dataset.' if upload["here"]
                   else 'You accepted a proposal of "{agent}" for {dataset}.', "agent.proposal_accept", applied=row["applied"], page=upload["page"])
            key_check.answered(_config(), row["grant"])
        return jsonify({"status": row["status"], **({"filters": row["filters"]} if upload["auto"] else {})})
    return _answer(run)


def decline(pid):
    def run():
        row = proposals.decline(_config(), _user(), pid, _body(form.decline_body, MAX_DECISION)["dataset"])
        _event(row, 'You declined a proposal of "{agent}" for {dataset}.', "agent.proposal_decline")
        key_check.answered(_config(), row["grant"])
        return jsonify({"status": row["status"]})
    return _answer(run)


def put_result(pid):
    def run():
        row = proposals.find(proposals.read(_config()), _user(), pid)
        with datasets.telling(_config(), g.agent_user, {"datasets": [row["dataset"]]}):       # what is kept is told to the agent
            upload = _body(form.result_body, MAX_RESULT)
            settled = proposals.opened(_config(), _user(), pid, upload)
            if settled and upload["phase"] == "discarded":
                return jsonify({"kept": False})
            if settled:
                _event(settled, 'A proposal of "{agent}" for {dataset} was applied without asking.', "agent.proposal_accept", applied=settled["applied"],
                       page=upload["page"], unasked=True)
                if settled["mode"] == "replace" and upload["panels"] is None:
                    return jsonify({"kept": True})          # on screen; what its panels show follows once they are drawn
            return jsonify({"kept": proposals.result(_config(), _user(), pid, upload)})
    return _answer(run)


def _cards(config, user):
    proposals.stop_ended(config, user)
    now = proposals.clock()
    return [{**form.public(row, "card", now=now), "always_asks": levels.always_asks(row)} for row in proposals.pending(config, user)]


ROUTES = (
    Route("proposal_get", "GET", "<pid>", get_one),
    Route("proposal_image", "GET", "<pid>/image", get_image),
    Route("proposal_accept", "POST", "<pid>/accept", accept, form.ACCEPT_BODY),
    Route("proposal_decline", "POST", "<pid>/decline", decline, form.DECLINE_BODY),
    Route("proposal_result", "POST", "<pid>/result", put_result, form.RESULT_BODY),
)


def add_to(bp):
    page = guard.page_guard(visitors=True)
    for route in ROUTES:
        bp.add_url_rule(f"{BASE}/{route.path}", route.endpoint, page(route.view), methods=[route.method])
    state_module.PROVIDERS["proposals"] = _cards
    if proposals.stamp not in state_module.STAMPS:
        state_module.STAMPS.append(proposals.stamp)
