"""``utils/real_place.py``: ``os.path.realpath``, with an error where a look at the path has no answer."""
import errno
import os

import pytest

from annzarro.utils import real_place as module

FORMS = ["d/s.zarr", "d", "direct", "around", "to_link/x", "up/../f", "d/./s.zarr/", "gone", "gone/below", "gone/../f", "f/below", "dangling", "dangling/x", "to_file_below"]


@pytest.fixture(params=["as Python does it", "step by step"])
def place(request, monkeypatch):
    """Both ways to it: a Python without ``ALLOW_MISSING`` goes step by step."""
    if request.param == "step by step":
        monkeypatch.setattr(module, "_MISSING", None)
    elif module._MISSING is None:
        pytest.skip("this Python has no ALLOW_MISSING")
    return module.real_place


@pytest.fixture
def tree(tmp_path):
    root = os.path.realpath(tmp_path)
    os.makedirs(f"{root}/d/s.zarr/x")
    os.makedirs(f"{root}/other/in")
    open(f"{root}/f", "w").close()
    for name, target in {"direct": f"{root}/d/s.zarr", "around": "d/../direct", "to_link": "around", "up": f"{root}/other/in", "dangling": f"{root}/none/there",
                         "to_file_below": "f/below", "loop": "loop"}.items():
        os.symlink(target, f"{root}/{name}")
    return root


@pytest.mark.parametrize("form", FORMS)
def test_it_is_the_real_path_and_what_is_not_there_goes_on_as_written(place, tree, form, monkeypatch):
    assert place(f"{tree}/{form}") == os.path.realpath(f"{tree}/{form}")
    monkeypatch.chdir(tree)
    assert place(form) == os.path.realpath(form)


def test_a_loop_of_links_has_no_place(place, tree):
    with pytest.raises(OSError) as said:
        place(f"{tree}/loop")
    assert said.value.errno == errno.ELOOP


@pytest.mark.parametrize("form", ["to_link/x", "around", "gone/below"])
def test_every_look_needs_its_answer_and_there_are_no_more_looks_than_before(place, tree, form, monkeypatch):
    real, looks = os.lstat, {"n": 0, "without": None}

    def lstat(path, *args, **kwargs):
        if not isinstance(path, int) and os.fsdecode(path).startswith(str(tree)):       # another thread may look at something else
            looks["n"] += 1
            if looks["n"] == looks["without"]:
                raise OSError(errno.EIO, "made-up error")
        return real(path, *args, **kwargs)
    monkeypatch.setattr(os, "lstat", lstat)

    def count(ask):
        looks["n"] = 0
        ask(f"{tree}/{form}")
        return looks["n"]
    looks["without"] = None
    before, now = count(os.path.realpath), count(place)
    assert before and (now <= before or form == "gone/below")       # what is not there is asked for again, one folder up, where it goes step by step
    for n in range(1, now + 1):
        looks.update(n=0, without=n)
        with pytest.raises(OSError) as said:
            place(f"{tree}/{form}")
        assert said.value.errno == errno.EIO, n


@pytest.mark.parametrize("code, offered", [(1, False), (50, False), (87, False), (1005, False), (5, True), (21, True), (64, True), (1117, True)])
def test_a_windows_drive_that_never_gives_real_paths_counts_as_realpath_has_it_and_any_other_error_is_one(place, tree, code, offered, monkeypatch):
    real = os.path.realpath

    def realpath(path, *, strict=False):
        if strict:
            error = OSError(errno.EINVAL, "made-up error")
            error.winerror = code
            raise error
        return real(path)
    monkeypatch.setattr(os.path, "realpath", realpath)
    if offered:
        with pytest.raises(OSError):
            place(f"{tree}/direct")
    else:
        assert place(f"{tree}/direct") == real(f"{tree}/direct")
