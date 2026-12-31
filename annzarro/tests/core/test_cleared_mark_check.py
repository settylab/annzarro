"""The check after an .h5ad file's "open for writing" mark was cleared: it judges the file as every read does, and says why the file
does not read in AnnZarro's own words."""
import h5py
import pytest

from annzarro.core import h5ad_write_flag as wf, store_confine
from annzarro.tests.core.test_h5ad_write_flag import make_file


@pytest.fixture(autouse=True)
def _reset():
    yield
    store_confine.configure(True, None, follow_h5ad_external_files=True)


def _mark(path):
    sb = wf.read_superblock(path)
    with open(path, "r+b") as fh:
        fh.seek(sb["offset"])
        body = bytearray(fh.read(sb["checksum_at"] - sb["offset"]))
        body[11] |= 1
        fh.seek(sb["offset"])
        fh.write(bytes(body) + wf.lookup3(bytes(body)).to_bytes(4, "little"))
    assert wf.write_flag_set(path)
    return path


def _clear(path, tmp_path):
    out = wf.clear_write_flag(path, state_dir=str(tmp_path / "state"), no_lock_check=True)
    assert out["status"] == "cleared" and not wf.write_flag_set(path)
    return out["reads"], out["error"]


@pytest.mark.parametrize("follow", [True, False])
def test_an_ordinary_file_reads_after_the_mark_is_cleared(tmp_path, follow):
    path = _mark(make_file(tmp_path / "a.h5ad"))
    store_confine.configure(follow, lambda: [str(tmp_path)], follow_h5ad_external_files=True)
    assert _clear(path, tmp_path) == (True, None)


def test_a_file_is_judged_after_the_mark_is_cleared(tmp_path):
    (tmp_path / "data").mkdir()
    make_file(tmp_path / "b.h5ad")
    for follow, expected in ((True, (True, None)), (False, (False, store_confine.REFUSAL))):
        path = make_file(tmp_path / "data" / f"a{follow}.h5ad")
        with h5py.File(path, "a", libver="latest") as f:
            f["more"] = h5py.ExternalLink(str(tmp_path / "b.h5ad"), "/")
        _mark(path)
        store_confine.configure(follow, lambda: [str(tmp_path / "data")], follow_h5ad_external_files=True)
        assert _clear(path, tmp_path) == expected


def test_why_a_file_does_not_read_is_said_in_our_own_words(tmp_path, caplog):
    path = make_file(tmp_path / "a.h5ad")
    with h5py.File(path, "r") as f:
        at = h5py.h5o.get_info(f["uns"].id).addr
    _mark(path)
    with open(path, "r+b") as fh:
        fh.seek(at)
        fh.write(b"\0" * 16)
    assert _clear(path, tmp_path) == (False, "the file does not open for reading")
    assert "does not read after its mark was cleared" in caplog.text
