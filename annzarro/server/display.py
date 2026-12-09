"""Plot display defaults as policy keys: the point style a new plot starts with.

``ui.defaults.point_size`` and ``ui.defaults.point_opacity`` have always been settings of the config file; they are declared here
so the admin Settings page shows them (area ``display``, "Plot display") beside the two settings of the automatic point style:

* ``ui.defaults.auto_opacity_level``: how opaque the automatic opacity draws crowded plots (``c / D`` of the rule in
  ``static/js/utils/auto-opacity.js``).
* ``ui.defaults.auto_size_scale``: a multiplier of the automatic size curve of crowded plots, never above ``point_size``
  (``static/js/utils/point-style.js``).

All four are server scope with no per-user override: a user already has the per-panel sliders and the session's default plot
style, and a third layer would make "automatic" mean different things for two people opening one link. The browser reads the
effective values (``static/js/utils/display-policy.js``); no restart is needed.
"""
from annzarro.server.policy.registry import Key, declare, policy_guide
from annzarro.server.policy.types import Float

AREA = "display"
SUBGROUP = "Automatic point style"
DEFAULTS_SUBGROUP = "Point defaults"

#: Where the browser and the generated Settings page find each setting (name -> (default, minimum, maximum))
LEVEL = "ui.defaults.auto_opacity_level"
SCALE = "ui.defaults.auto_size_scale"
SIZE = "ui.defaults.point_size"
OPACITY = "ui.defaults.point_opacity"


def _declare():
    common = dict(scope="server", combine="override", area=AREA, client=True, restart=False)
    declare(Key(
        name=SIZE, type=Float(0.4, 20), default=5, label="Default point size", subgroup=DEFAULTS_SUBGROUP,
        description="The size in pixels a plot of a few cells draws its points at, and the size the automatic size shrinks from for crowded "
                    "plots. Default 5. A size a user sets on a plot is not affected.",
        config_path=SIZE, guide=policy_guide(SIZE), **common))
    declare(Key(
        name=OPACITY, type=Float(0.002, 1), default=1.0, label="Default point opacity", subgroup=DEFAULTS_SUBGROUP,
        description="The opacity a plot of a few cells draws its points at, and the most the automatic opacity gives a crowded plot. "
                    "Default 1, opaque. An opacity a user sets on a plot is not affected.",
        config_path=OPACITY, guide=policy_guide(OPACITY), **common))
    declare(Key(
        name=LEVEL, type=Float(0.02, 2), default=0.2, label="Automatic opacity level", subgroup=SUBGROUP,
        description="How opaque automatic point opacity draws crowded plots. Higher is more opaque. Default 0.2. Opacity a user sets is not affected.",
        config_path=LEVEL, guide=policy_guide(LEVEL), **common))
    declare(Key(
        name=SCALE, type=Float(0.25, 4), default=1, label="Automatic point size scale", subgroup=SUBGROUP,
        description="Scales the automatic point size of crowded plots. Plots with few points keep the default point size. Default 1. "
                    "A size a user sets is not affected.",
        config_path=SCALE, guide=policy_guide(SCALE), **common))


_declare()
