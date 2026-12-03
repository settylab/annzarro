"""Export ``linkage.npz`` as ``linkage.json.gz`` (gzip of the JSON) so the Node tests of ``utils/hclust.js`` need no Python at test time.

Needs numpy only: ``python export_linkage_json.py`` (any environment). ``build()`` is what
``tests/core/test_linkage_json.py`` compares with the committed file, so the JSON cannot go stale when the oracle
is regenerated. Layout: ``{"cases": {<case>: {"rows": n, "cols": m, "X": [[...], ...],
"dist": {<distance>: [condensed]}, "Z": {"<distance>_<method>": [[a, b, height, size], ...]},
"leaves": {"<distance>_<method>": [...]}}}}``. Floats are written as ``repr`` does, which round-trips exactly.
"""
import gzip
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CASES = ("means_ct", "genes_ct", "cells40", "rand40")
COMBOS = ("correlation_complete", "correlation_average", "euclidean_complete", "euclidean_average", "euclidean_ward")


def write_gz_text(path, text):
    """gzip without a file name or time stamp: the same text gives the same bytes (see _common.write_gz_text)."""
    with open(path, "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=9) as gz:
        gz.write(text.encode("utf-8"))


def build(npz_path=None):
    z = np.load(npz_path or os.path.join(HERE, "linkage.npz"), allow_pickle=False)
    cases = {}
    for case in CASES:
        X = z[f"{case}__X"]
        cases[case] = {
            "rows": int(X.shape[0]),
            "cols": int(X.shape[1]),
            "X": X.tolist(),
            "dist": {d: z[f"{case}__dist_{d}"].tolist() for d in ("correlation", "euclidean")},
            "Z": {c: z[f"{case}__Z_{c}"].tolist() for c in COMBOS},
            "leaves": {c: z[f"{case}__leaves_{c}"].astype(int).tolist() for c in COMBOS},
        }
    return {"cases": cases}


if __name__ == "__main__":
    # gzip: the oracle folder has a size budget (test_size_budget); the text is what json.dump wrote before
    write_gz_text(os.path.join(HERE, "linkage.json.gz"), json.dumps(build(), separators=(",", ":")) + "\n")
