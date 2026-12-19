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
SUBGROUP = "Crowded plots"
DEFAULTS_SUBGROUP = "Small plots"

#: Where the browser and the generated Settings page find each setting (name -> (default, minimum, maximum))
LEVEL = "ui.defaults.auto_opacity_level"
SCALE = "ui.defaults.auto_size_scale"
SIZE = "ui.defaults.point_size"
OPACITY = "ui.defaults.point_opacity"


#: The words of the four settings, for the admin Settings page and the desktop Settings window alike: name -> (label, description)
TEXT = {
    LEVEL: ("Opacity level",
            "How opaque crowded plots are drawn. Higher is more opaque. Applies once points start to overlap. Default 0.2. "
            "An opacity set on a plot is not affected."),
    SCALE: ("Point size scale",
            "Scales how far points shrink in crowded plots. 1 is the default curve; never larger than the small-plot size. "
            "A size set on a plot is not affected."),
    SIZE: ("Point size",
           "The size for plots of up to about 1,000 points. Crowded plots shrink from it. Default 5. "
           "A size set on a plot is not affected."),
    OPACITY: ("Point opacity",
              "The opacity for plots of up to about 1,000 points, and the most a crowded plot gets. Default 1, opaque. "
              "An opacity set on a plot is not affected."),
}


def _declare():
    common = dict(scope="server", combine="override", area=AREA, client=True, restart=False)
    for name, type_, default, subgroup in ((LEVEL, Float(0.02, 2), 0.2, SUBGROUP), (SCALE, Float(0.25, 4), 1, SUBGROUP),
                                           (SIZE, Float(0.4, 20), 5, DEFAULTS_SUBGROUP),
                                           (OPACITY, Float(0.002, 1), 1.0, DEFAULTS_SUBGROUP)):
        label, description = TEXT[name]
        declare(Key(name=name, type=type_, default=default, label=label, subgroup=subgroup, description=description,
                    config_path=name, guide=policy_guide(name), **common))


_declare()
