"""Shared by the moments-cache tests: stores whose chunks are old enough to be summed, and the one-shot reference."""
import os
import time

import numpy as np

from annzarro.core import get_reader
from annzarro.core import moments_cache as mc


def settle(path, age_s=600.0):
    """Give every file of the store an mtime ``age_s`` seconds ago: a store written long ago (a block is summed only
    once its newest chunk is older than ``mc.RACY_S``)."""
    then = time.time() - age_s
    if os.path.isdir(path):
        for folder, _, names in os.walk(path):
            for name in names:
                os.utime(os.path.join(folder, name), (then, then))
    else:
        os.utime(path, (then, then))
    return path


def build(path, layer="X", **kw):
    """The reference of ``layer``, the cache made or brought up to date: ``(Reference, progress events)``."""
    with mc.open_layer(get_reader(path), path, layer) as view:
        events, ref = mc.drain(mc.ensure(view, **kw))
    return ref, events


def assess(path, layer="X"):
    with mc.open_layer(get_reader(path), path, layer) as view:
        return mc.assess(view)


def truth(x):
    """Per gene, from the definition on the dense matrix in float64: ``n, mean, sd, lo, hi, usable``."""
    v = np.asarray(x, dtype=np.float64)
    n_var = v.shape[1]
    n, mean, sd, lo, hi = (np.zeros(n_var) for _ in range(5))
    usable = np.zeros(n_var, dtype=bool)
    for g in range(n_var):
        col = v[:, g][np.isfinite(v[:, g])]
        n[g] = col.size
        if col.size:
            mean[g] = col.mean()
            sd[g] = np.sqrt(((col - mean[g]) ** 2).mean())
            lo[g], hi[g] = col.min(), col.max()
            usable[g] = lo[g] < hi[g] and sd[g] > 0
    return n, mean, sd, lo, hi, usable
