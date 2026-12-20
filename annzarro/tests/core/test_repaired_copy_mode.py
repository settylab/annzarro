"""``annzarro store repair --copy-to``: the copy has the mode of the file."""
import os
import stat

import pytest

from annzarro.core import dataset_panel_sets as ps, h5ad_panel_sets as hp
from annzarro.tests.core.test_dataset_panel_sets_h5ad import damage, make_store, reads, sample_set

pytestmark = pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
SETS = "uns/annzarro/panel_sets/sets"


@pytest.fixture
def path(tmp_path):
    path = make_store("h5ad", tmp_path, {"A": sample_set("A")}, default="A")
    damage(path, SETS, "links")
    return path


@pytest.fixture
def umask():
    before = os.umask(0o022)
    yield os.umask
    os.umask(before)


@pytest.mark.parametrize("mode, mask, copied", [(0o600, 0o022, 0o600), (0o640, 0o022, 0o640), (0o644, 0o022, 0o644),
                                                (0o664, 0o002, 0o664), (0o644, 0o077, 0o600)])
def test_a_repaired_copy_has_the_mode_of_the_file(path, tmp_path, umask, mode, mask, copied):
    os.chmod(path, mode)
    umask(mask)
    out = str(tmp_path / "fixed.h5ad")
    assert hp.repair(path, copy_to=out)["copy"] == out
    assert oct(stat.S_IMODE(os.stat(out).st_mode)) == oct(copied)
    assert reads(out, SETS)


def test_the_copy_has_its_mode_from_the_start(path, tmp_path, umask, monkeypatch):
    os.chmod(path, 0o600)
    out = str(tmp_path / "fixed.h5ad")
    seen = []
    real = hp.h5py.File

    def opened(name, mode="r", **kw):
        handle = real(name, mode, **kw)
        if str(name) == out:
            seen.append(oct(stat.S_IMODE(os.stat(out).st_mode)))
        return handle
    monkeypatch.setattr(hp.h5py, "File", opened)
    hp.repair(path, copy_to=out)
    assert seen == ["0o600"]


def test_an_existing_file_is_left_alone(path, tmp_path):
    out = tmp_path / "there.h5ad"
    out.write_text("mine")
    with pytest.raises(ps.PanelSetError) as err:
        hp.repair(path, copy_to=str(out))
    assert "exists already" in err.value.message and out.read_text() == "mine"


def test_a_copy_that_failed_does_not_block_the_next_try(path, tmp_path, monkeypatch):
    out = str(tmp_path / "fixed.h5ad")

    def full(*args):
        raise OSError(28, "No space left on device")
    with monkeypatch.context() as m:
        m.setattr(hp, "_copy_members", full)
        with pytest.raises(OSError, match="No space left"):
            hp.repair(path, copy_to=out)
    assert not os.path.exists(out)
    assert hp.repair(path, copy_to=out)["copy"] == out and reads(out, SETS)
