"""Layered testing (L1 / L2 / L3): the pieces that live next to the tests.

``plugin`` is the pytest side (``--select-from`` and the durations recorder); the conftest delegates to
it. ``config.json`` holds the numbers the gate reads (lint cap, budgets). Tests are pruned from the sdist
(MANIFEST.in), so nothing here ships.
"""
