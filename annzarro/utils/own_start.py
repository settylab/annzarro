"""Runs a module of the AnnZarro this file belongs to; started by own_program.command(), not imported.

The package is loaded by its place, so a checkout that is not installed runs too, and its folder is not put in front of
the other packages.
"""
import sys

if __name__ == "__main__":
    import os
    import runpy
    from importlib.machinery import PathFinder
    from importlib.util import module_from_spec
    from pathlib import Path

    spec = PathFinder.find_spec("annzarro", [str(Path(os.path.abspath(__file__)).parents[2])])
    sys.modules["annzarro"] = own = module_from_spec(spec)
    spec.loader.exec_module(own)
    runpy.run_module(sys.argv.pop(1), run_name="__main__", alter_sys=True)
