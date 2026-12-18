"""The memory bound on every layout of the names' store (ruling J4b-r2, J4b-r4): one cold plot_spec of a stored set without Values at 3,000,000 cell
names adds under 600 MB peak RSS, the names read INCLUDED, and redacts (``stored_table`` + ``redactor``) in under 2 s, whatever the store's format,
chunking, dtype and name length. A layout the read guard (``names_cache.NAMES_READ_LIMIT``) turns away must use the free-text mode, still leak no
name, and hold the same bound. The names read is timed beside the redaction (reported; the target of 3 s is not asserted: see ``READ_SECONDS_TARGET``).

Each case builds its store in a subprocess (zarr format 3 needs ANNZARRO_TEST_ZARR_FORMAT=3 there) and measures a FRESH child
(``test_review_probe_tool8_cost._child``: VmHWM after /proc/self/clear_refs less the RSS before the store opens). The numbers are printed and
warned so a run's log carries them."""
import json
import warnings

import pytest

from annzarro.tests.agent.plotspec import test_review_probe_tool9_cost as nine

N = nine.N
MB_BOUND = 600
SECONDS_BOUND = 2.0
READ_SECONDS_TARGET = 3.0                            # reported, not asserted

# case: (names kind, chunks, compressor, dtype, zarr format, the mode expected: "kept" = the names are read and redacted by name, "fallback" = free text)
LAYOUTS = {
    "v2_default_chunks_54": ("many_heads", None, "default", "vlen", 2, "kept"),
    "v3_default_chunks_54": ("many_heads", None, "default", "vlen", 3, "kept"),
    "v2_chunks_1m_54": ("many_heads", 1_000_000, "default", "vlen", 2, "kept"),
    "v3_chunks_1m_54": ("many_heads", 1_000_000, "default", "vlen", 3, "kept"),
    "v2_one_chunk_54": ("many_heads", 3_000_000, "default", "vlen", 2, "kept"),
    "v3_one_chunk_54": ("many_heads", 3_000_000, "default", "vlen", 3, "kept"),
    "v2_fixed_width_U104_default": ("many_heads", None, "default", "U", 2, "kept"),
    "v2_fixed_width_U104_65536": ("many_heads", 65_536, "default", "U", 2, "kept"),
    "v2_default_chunks_82": ("len60_104", None, "default", "vlen", 2, "kept"),
    "v3_default_chunks_82": ("len60_104", None, "default", "vlen", 3, "kept"),
    "v2_chunks_1m_82": ("len60_104", 1_000_000, "default", "vlen", 2, "kept"),
    "v2_one_chunk_82": ("len60_104", 3_000_000, "default", "vlen", 2, "fallback"),
    "v3_one_chunk_82": ("len60_104", 3_000_000, "default", "vlen", 3, "kept"),            # round 12: its chunk (zstd) holds ~ 330 MB while parsed, which fits; 441 MB peak (job 14306380)
    "v2_uncompressed_one_chunk_82": ("len60_104", 3_000_000, "none", "vlen", 2, "fallback"),
}


@pytest.mark.parametrize("case", list(LAYOUTS))
def test_one_cold_plot_spec_holds_the_memory_bound_on_every_store_layout(case, tmp_path_factory):
    names, chunks, compressor, dtype, fmt, expected = LAYOUTS[case]
    if fmt == 3:
        from annzarro.tests import zarr_compat
        if not zarr_compat.ZARR_V3:
            pytest.skip("a format 3 store needs zarr 3 to be written")
    built = nine._build_store(tmp_path_factory.mktemp("lay_" + case), names, chunks, compressor, dtype, fmt)
    run = nine._measure(built)
    kept = N in run["cached_set_sizes"]
    mode = "kept" if kept else "fallback"
    msg = (f"scale-layouts {case}: names {built['lengths']} lengths avg {built['avg_len']} chars; mode {mode}; names read {run['cold_parts_s']['read']:.2f} s "
           f"(target {READ_SECONDS_TARGET:.0f} s), redaction {run['cold_redaction_s']:.2f} s, whole cold call {run['cold_s']:.2f} s, peak added "
           f"{run['peak_added_mb']:.0f} MB, retained {run['retained_after_1_mb']:.0f} MB, set {[round(x) for x in run['names_set_bytes_mb']]} MB {run.get('set_kinds')}")
    print("\n" + msg)
    warnings.warn(msg, stacklevel=1)
    assert not run["leaked"], f"a planted name stands in the answer | {msg}"
    assert mode == expected, f"expected {expected} | {msg}"
    if mode == "fallback":
        assert run["free_text_mode"], f"the names are unreadable and the answer does not say its free text is withheld | {msg}"
    else:
        assert not run["free_text_mode"], f"the names were read and the answer is in the free-text mode | {msg}"
    assert run["cold_redaction_s"] < SECONDS_BOUND, f"redaction {run['cold_redaction_s']:.2f} s | {msg}"
    assert run["peak_added_mb"] < MB_BOUND, f"peak added {run['peak_added_mb']:.0f} MB over {MB_BOUND} | {msg}"
