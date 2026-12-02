"""S2: the V8-ranges-to-lines converter and the per-test record format."""
import json

from annzarro.tests.layers import cov_format, cov_v8


def _fn(*ranges):
    return {"ranges": [{"startOffset": s, "endOffset": e, "count": c} for s, e, c in ranges]}


def _src(tmp_path, text):
    p = tmp_path / "m.js"
    p.write_bytes(text.encode("utf-8"))      # exact bytes (CRLF kept)
    return str(p)


def _units(text):
    return len(text.encode("utf-16-le")) // 2


def test_a_function_that_ran_covers_its_lines_and_one_that_did_not_does_not(tmp_path):
    text = "function a() {\n  return 1;\n}\nfunction b() {\n  return 2;\n}\n"
    split = text.index("function b")
    path = _src(tmp_path, text)
    got = cov_v8.covered_lines(path, [_fn((0, len(text), 1), (split, len(text) - 2, 0))])
    assert got == [1, 2, 3, 6]          # b's body is a hole; its closing brace is outside the hole


def test_nested_ranges_the_inner_one_wins_in_both_directions(tmp_path):
    text = "run();\nif (x) {\n  never();\n}\nafter();\nfunction f() {\n  inner();\n}\n"
    path = _src(tmp_path, text)
    a = text.index("never")
    off = text.index("function f")
    inner = text.index("inner")
    ranges = [(0, len(text), 1), (a, a + 8, 0),                         # a hole inside covered code
              (off, len(text), 0), (inner, inner + 8, 1)]               # covered code inside a hole
    assert cov_v8.covered_lines(path, [_fn(*ranges)]) == [1, 2, 4, 5, 7]


def test_range_order_does_not_matter_but_an_outer_range_listed_after_an_inner_one_at_the_same_start_loses(tmp_path):
    text = "a();\nb();\n"
    path = _src(tmp_path, text)
    outer, inner = (0, len(text), 1), (0, 5, 0)
    assert cov_v8.covered_lines(path, [_fn(inner, outer)]) == cov_v8.covered_lines(path, [_fn(outer, inner)]) == [2]


def test_offsets_count_utf16_units_so_an_astral_character_shifts_by_two(tmp_path):
    text = "const s = '\U0001F600\U0001F600';\nfoo();\nbar();\n"
    path = _src(tmp_path, text)
    got = cov_v8.covered_lines(path, [_fn((_units(text[:text.index("bar")]), _units(text), 1))])
    assert got == [3]                   # with code-point offsets the range would start inside line 2
    got = cov_v8.covered_lines(path, [_fn((_units(text[:text.index("foo")]), _units(text), 1))])
    assert got == [2, 3]


def test_a_multibyte_bmp_character_is_one_unit(tmp_path):
    text = "const s = 'héllo 中文';\nfoo();\n"
    path = _src(tmp_path, text)
    assert cov_v8.covered_lines(path, [_fn((_units(text[:text.index("foo")]), _units(text), 1))]) == [2]


def test_blank_comment_and_block_comment_lines_are_not_lines(tmp_path):
    text = ("// header\n\n/* block\n   still block\n*/\nconst a = 1;\n  \n"
            "/* one line */\nconst b = 2; // trailing\n/* lead */ const c = 3;\n")
    path = _src(tmp_path, text)
    got = cov_v8.covered_lines(path, [_fn((0, _units(text), 1))])
    assert got == [6, 9, 10]


def test_code_after_a_block_comment_that_closes_mid_line_counts(tmp_path):
    text = "/* start\n   end */ run();\nnext();\n"
    path = _src(tmp_path, text)
    assert cov_v8.covered_lines(path, [_fn((0, len(text), 1))]) == [2, 3]


def test_crlf_files_and_a_missing_final_newline(tmp_path):
    text = "a();\r\nb();\r\nc();"
    path = _src(tmp_path, text)
    got = cov_v8.covered_lines(path, [_fn((0, len(text), 0), (text.index("b"), text.index("b") + 4, 1))])
    assert got == [2]


def test_offsets_past_the_end_are_clamped(tmp_path):
    path = _src(tmp_path, "a();\n")
    assert cov_v8.covered_lines(path, [_fn((0, 10_000, 1))]) == [1]
    assert cov_v8.covered_lines(path, [_fn((0, 10_000, 1), (3, 20_000, 0))]) == [1]


def test_an_empty_file_has_no_lines(tmp_path):
    assert cov_v8.covered_lines(_src(tmp_path, ""), []) == []


def test_a_changed_file_is_re_read_not_served_from_the_cache(tmp_path):
    path = _src(tmp_path, "a();\n")
    assert cov_v8.covered_lines(path, [_fn((0, 100, 1))]) == [1]
    (tmp_path / "m.js").write_text("a();\nb();\nc();\n")
    assert cov_v8.covered_lines(path, [_fn((0, 100, 1))]) == [1, 2, 3]


def test_runs_round_trip():
    lines = [1, 2, 3, 7, 9, 10]
    assert cov_v8.runs(lines) == [[1, 3], [7, 7], [9, 10]]
    assert sorted(cov_v8.unruns(cov_v8.runs(lines))) == lines
    assert cov_v8.runs([]) == []


def test_records_merge_by_union_and_are_order_independent(tmp_path):
    out = str(tmp_path)
    cov_format.write_record(out, "t.py::a[x]", "browser", js={"static/js/a.js": [1, 2, 9]}, wall_s=1.234)
    cov_format.write_record(out, "t.py::a[x]", "browser", js={"static/js/a.js": [3], "static/js/b.js": [5]},
                            py={"annzarro/s.py": [10, 11]})
    cov_format.write_record(out, "t.py::a[x]", "browser", js={"static/js/a.js": [3]})        # repeat: no change
    (rec,) = cov_format.load_records(out)
    assert rec["test"] == "t.py::a[x]" and rec["kind"] == "browser" and rec["wall_s"] == 1.23
    assert rec["js"] == {"static/js/a.js": [[1, 3], [9, 9]], "static/js/b.js": [[5, 5]]}
    assert rec["py"] == {"annzarro/s.py": [[10, 11]]}
    assert cov_format.to_sets(rec, "js")["static/js/a.js"] == {1, 2, 3, 9}


def test_node_ids_that_differ_only_in_punctuation_get_distinct_files(tmp_path):
    out = str(tmp_path)
    cov_format.write_record(out, "t.py::a[x/y]", "python")
    cov_format.write_record(out, "t.py::a[x_y]", "python")
    assert len(cov_format.load_records(out)) == 2


def test_several_shard_folders_load_as_one_sorted_list(tmp_path):
    cov_format.write_record(str(tmp_path / "s1"), "b", "python")
    cov_format.write_record(str(tmp_path / "s2"), "a", "python")
    assert [r["test"] for r in cov_format.load_records([str(tmp_path / "s1"), str(tmp_path / "s2"), str(tmp_path / "none")])] == ["a", "b"]
    assert json.loads(open(cov_format.record_path(str(tmp_path / "s1"), "b")).read())["v"] == cov_format.VERSION
