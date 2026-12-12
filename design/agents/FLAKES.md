# Flake suspects

One entry per suspect: test id, commit, Slurm job, failure, `--repeat 5` result, classification.

| Test | Commit | Failed in | Repeat 5 alone | Classification |
|---|---|---|---|---|
| `annzarro/tests/utils/test_stop_pid_file.py::test_stops_an_annzarro_process` | 687ad2ce | full suite 13967649 task 0 (`assert 1 == 0`) | 5/5 pass (13969281) | flake under load (`-n 5` python lane); watch |
| `annzarro/tests/e2e/test_subset_parts_browser.py::test_stepping_parts_loads_disjoint_cells_that_cover_the_dataset` | 687ad2ce | full suite 13967649 task 0 (60 s `wait_for_function` timeout) | 5/5 pass (13969281) | flake under load (browser e2e inside the `-n 5` python lane); watch |
| `annzarro/tests/server/test_text_index.py::test_a_crawl_cut_by_its_time_is_kept_and_the_next_one_continues_from_it` | 88d24792 (code untouched by the agent work) | full suite 13969284 task 0 | 5/5 pass (13969600) | flake under load (time-budgeted crawl inside the `-n 5` python lane); watch |
| `annzarro/tests/browser/test_split_motion.py::test_split_motion_ends_where_layout_did[h]` | 687ad2ce and c3791f1f | full suite 13970329 shard 2 (`(638, 1280, [])`) | repeat 20: baseline 15/20 (13970526), M1 head 18/20 (13970527), same assertion | pre-existing flake (baseline fails as often); not caused by the agent work; candidate for the laptop to look at |

Not flakes (reproducible on the nexus at baseline, in LAPTOP-QUEUE.md): LQ1 bundle gzip (zlib-ng), LQ2 rapid settle
large-three_plots_in_turn (5/5 fail), LQ3 listing signatures (coarse mtime).
