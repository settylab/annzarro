"""The join of the export with the reference package (M3B-PLAN lane 12).

A module of this package is one family of adapters: plain Python with ``NEEDS`` and ``ADAPTERS`` (see ``annzarro.agent.plotspec.export``),
copied whole into the exported script, so it imports numpy and the standard library only, imports no other module of the package and never
names the product. This file is not copied: it reads the reference package and the adapter modules as text and gives them to the export.
"""
import importlib
import inspect
import pkgutil
from pathlib import Path

from annzarro.agent.plotspec import export, reference


def reference_modules():
    """``{function name: (module source text, rule ids)}`` for every marked reference function, rule ids as a step names them (``bin.log@1``)."""
    for info in pkgutil.iter_modules(reference.__path__):
        importlib.import_module(f"{reference.__name__}.{info.name}")
    modules = {}
    for rule_id, (version, function) in sorted(reference.REFERENCES.items()):
        text = Path(inspect.getsourcefile(function)).read_text(encoding="utf-8")
        modules.setdefault(function.__name__, (text, []))[1].append(f"{rule_id}@{version}")
    return modules


def adapter_modules():
    """``{module name: source text}`` of the adapter modules of this package."""
    return {path.stem: path.read_text(encoding="utf-8") for path in sorted(Path(__file__).parent.glob("*.py")) if path.stem != "__init__"}


def full_script(spec, numbers=None, classes=None, limit=export.MAX_SCRIPT_BYTES):
    """The export of ``spec`` with every reference function and adapter this version has."""
    return export.script(spec, reference_modules(), numbers=numbers, classes=classes, adapters=adapter_modules(), limit=limit)
