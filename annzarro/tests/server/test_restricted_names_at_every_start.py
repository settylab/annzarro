"""
A restricted user is shown a dataset by the same name at every start of the server, and the name opens it.

The order of a Python set changes from one process to the next, so each start here is a process of its own, with its own
PYTHONHASHSEED: this file, run as a program, which prints what one start does for each way to write the data directories.
"""
import json
import os
import subprocess
import sys
from urllib.parse import quote

import pytest

STARTS, AT_ONCE = 40, 4


def setups(top):
    """``{name: (working directory, home, data_dir, allowed_dirs)}``."""
    lab, above, home = os.path.join(top, "lab"), os.path.join(top, "lab", "above"), os.path.join(top, "home")
    data, first, inner = os.path.join(above, "data"), os.path.join(top, "first"), os.path.join(above, "data", "shelf")
    ways = {"data": (above, home, "data"), "above/data": (lab, home, "above/data"), "./data": (above, home, "./data"),
            "../data": (os.path.join(above, "near"), home, "../data"), "~/data": (top, above, "~/data"), "full": (top, home, data),
            "with a slash": (top, home, data + "/"), "link": (top, home, os.path.join(lab, "alias"))}
    found = {f"data_dir {way}": (*where, []) for way, where in ways.items()}
    found.update({f"allowed_dirs {way}": (cwd, its_home, first, [text]) for way, (cwd, its_home, text) in ways.items()})
    found.update({"inner second": (top, home, data, [inner]), "outer second": (top, home, inner, [data]),
                  "relative, inner second": (above, home, "data", ["data/shelf"]), "relative, outer second": (above, home, "data/shelf", ["data"])})
    return found


#: What is granted below the folder ``above``, and the dataset that is asked for.
GRANTS = {"the folder": (["data"], "data/shelf/d.zarr"), "below it": (["data/shelf"], "data/shelf/d.zarr"),
          "a dataset": (["data/shelf/d.zarr"], "data/shelf/d.zarr"),
          "one in another": (["data/shelf", "data/shelf/deep"], "data/shelf/deep/e.zarr"),
          "a folder of the same name": (["data/shelf"], "data/shelf/data/f.zarr"),
          "a grant of the same name": (["data/shelf", "near/data"], "near/data/shelf/g.zarr")}


def one_start(top):
    """``{setup: {grant: {"grants": ..., "shown": ..., "opens": ...}}}`` of this process."""
    from flask import Flask

    from annzarro.server import access, path_display
    told = {}
    for setup, (cwd, home, data_dir, allowed) in setups(top).items():
        os.chdir(cwd)
        os.environ["HOME"] = home
        for number, (grant, (_, dataset)) in enumerate(GRANTS.items()):
            app, more = Flask("one start"), [os.path.join(top, "lab", "above", "near")] if grant == "a grant of the same name" else []
            app.config.update(data_dir=data_dir, allowed_dirs=allowed + more, state_dir=os.path.join(top, "state", str(number)), auth_enabled=True,
                              user_file=os.path.join(top, "state", str(number), "users.json"), cache_dir=os.path.join(top, "cache"),
                              panel_sets_dir=os.path.join(top, "sets"), log_file=os.path.join(top, "logs", "t.log"))
            real = os.path.join(top, "lab", "above", *dataset.split("/"))
            with app.test_request_context():
                grants = path_display.anchors_of(access.grants_of("bob"))
                texts = [real] + [os.path.join(text, os.path.relpath(real, os.path.realpath(os.path.expanduser(text))))
                                  for text in (data_dir, *allowed) if real.startswith(os.path.realpath(os.path.expanduser(text)) + os.sep)]
                shown = [path_display.hide(access.display_path("bob", real), "bob")]
                shown += [path_display.hide(text, "bob") for path in texts for text in (path, json.dumps({"a": path}), quote(path, safe=""))]
                opens = path_display.resolve("bob", shown[0]) or access._resolve_name(app.config, shown[0])
                told.setdefault(setup, {})[grant] = {
                    "grants": len(grants), "shown": shown, "opens": os.path.realpath(opens)}
    return told


@pytest.fixture(scope="module")
def starts(tmp_path_factory):
    """``(top, what each of the starts told)``."""
    from annzarro.server import access
    top = os.path.realpath(tmp_path_factory.mktemp("starts"))
    above = os.path.join(top, "lab", "above")
    for folder in ("near/data/shelf/g.zarr", "data/shelf/d.zarr", "data/shelf/deep/e.zarr", "data/shelf/data/f.zarr"):
        os.makedirs(os.path.join(above, folder))
        with open(os.path.join(above, folder, ".zgroup"), "w") as f:
            f.write('{"zarr_format": 2}')
    for folder in ("first", "home"):
        os.mkdir(os.path.join(top, folder))
    os.symlink(os.path.join(above, "data"), os.path.join(top, "lab", "alias"))
    for number, (granted, _) in enumerate(GRANTS.values()):
        state = os.path.join(top, "state", str(number))
        os.makedirs(state)
        config = {"data_dir": os.path.join(above, "data"), "allowed_dirs": [os.path.join(above, "near")], "state_dir": state,
                  "user_file": os.path.join(state, "users.json"), "auth_enabled": True}
        for path in granted:
            access.add_grant(config, "bob", "auto", os.path.join(above, path), actor="alice")
        access.set_restricted(config, "bob", True)
    tree = os.path.abspath(os.path.join(os.path.dirname(__file__), *[os.pardir] * 3))
    told = []
    for begin in range(0, STARTS, AT_ONCE):
        running = [subprocess.Popen([sys.executable, os.path.abspath(__file__), top], stdout=subprocess.PIPE, text=True, cwd=top,
                                    env={**os.environ, "PYTHONPATH": tree, "PYTHONHASHSEED": str(seed)}) for seed in range(begin, begin + AT_ONCE)]
        for one in running:
            out = one.communicate(timeout=300)[0]
            assert one.returncode == 0
            told.append(json.loads(out))
    return top, told


#: Where a folder or a grant is called just as ``data_dir`` is written, its name is left out. That is so since before these tests.
OLD = {("data_dir data", "a folder of the same name"), ("data_dir data", "a grant of the same name"),
       ("relative, inner second", "a folder of the same name"), ("relative, inner second", "a grant of the same name"),
       ("relative, outer second", "a grant of the same name")}


def cases(old=()):
    return [pytest.param(setup, grant, id=f"{setup}, {grant}", marks=old if (setup, grant) in OLD else ()) for setup in setups("") for grant in GRANTS]


@pytest.mark.parametrize("setup,grant", cases(pytest.mark.xfail(strict=True, reason="a folder called just as data_dir is written is left out of a name")))
def test_every_start_shows_the_same_name_and_it_opens_the_dataset(starts, setup, grant):
    top, told = starts
    real = os.path.join(top, "lab", "above", *GRANTS[grant][1].split("/"))
    for start in told:
        one = start[setup][grant]
        assert one["grants"] == len(GRANTS[grant][0])
        assert one["shown"] == told[0][setup][grant]["shown"]
        assert one["opens"] == real, one["shown"][0]
        assert top not in one["shown"][0]                # the name of the dataset; the other texts only have to be the same at each start


if __name__ == "__main__":
    print(json.dumps(one_start(sys.argv[1])))
