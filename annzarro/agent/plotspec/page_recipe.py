"""The ``recipe`` of the score request, as the page makes it from a gene signature's stored configuration.

The page cleans a stored configuration before it sends anything (``static/js/utils/gene-signature.js`` ``normalizeRecipe`` and
``serverRecipe``, ``signature-options.js`` ``normalizeOptions``, ``options-model.js`` ``cleanWhole`` and ``cleanThreshold``): a clip that is not
a number above 0 becomes the default, a seed that is not a whole number from 0 up is none, ``bins`` and ``controls`` outside their range take
the default, a gene on both sides counts as up. The server refuses the uncleaned form, so a signature that is a scoring or a grouping source
must go through the same rule here: this module ports it, and ``annzarro/tests/js/signature-recipe.test.mjs`` writes what the page makes of a
table of stored configurations into ``annzarro/tests/data/signature_recipe_vectors.json``, which ``test_signature_recipe.py`` holds this port to.

Not ported, and refused rather than guessed: a configuration made before decision 31 (a stored ``offered`` or ``layers`` list), whose method and
layer the page finds by a rule of its own (the page ignores a non-list ``offered``/``layers``; this port refuses on the key, since signatures have no
normaliser in ``_normalize.py``); where the caller names the method and the layer, such a list is never read and nothing is refused.
"""
import math

from annzarro.core import gene_score

DEFAULT_CLIP, DEFAULT_BINS, DEFAULT_CONTROLS = 10, 25, 50
BINS_RANGE, CONTROLS_RANGE = (2, 200), (1, 1000)
METHODS = ("zscore_mean", "mean", "sum", "control_adjusted", "fraction_of_genes", "fraction_of_total")
DEFAULT_METHOD, DEFAULT_INPUT = "zscore_mean", "X"


def _double(v):
    """What ``JSON.parse`` holds of a stored number: the double (an int past 2^53 rounds; one past the double range is Infinity, no number)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return v
    try:
        return float(v)
    except OverflowError:
        return None


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and isinstance(_double(v), float) and math.isfinite(_double(v))


def _is_integer(v):
    """``Number.isInteger`` of the parsed double: a whole number, a float with no fraction included (JSON has one number type)."""
    v = _double(v)
    return _is_number(v) and v.is_integer()


def _names(value):
    """``cleanNames``: text only, no empty name, no duplicate, sorted by UTF-16 code unit (the page's ``<``)."""
    return sorted({n for n in value if isinstance(n, str) and n} if isinstance(value, list) else (), key=lambda n: n.encode("utf-16-be", "surrogatepass"))


def _whole(value, fallback, bounds):
    return int(_double(value)) if _is_integer(value) and bounds[0] <= _double(value) <= bounds[1] else fallback


def _unsure(what):
    from annzarro.agent.plotspec.evaluate import Refused
    return Refused("input_not_ok", f"The signature holds a configuration of an older version ({what}); its method and layer are not derived here.")


def _method_of(config):
    """The method the page reads from a stored configuration (``legacyPair``); refused for an old one."""
    if "offered" in config:
        raise _unsure("a list of offered methods")
    method = config.get("method")
    method = gene_score.METHOD_ALIASES.get(method, method) if isinstance(method, str) else method       # an old id, as the page's readAliases reads it
    return method if method in METHODS else DEFAULT_METHOD


def _input_of(config):
    value = config.get("input")
    if isinstance(value, str) and value:
        return value
    if "layers" in config:
        raise _unsure("a list of layers")
    return DEFAULT_INPUT


def page_recipe(config, method=None, step=None, layer=None):
    """The ``recipe`` of the request the page sends for the signature ``config`` (``serverRecipe``: the eleven keys, no title).

    ``method`` and ``layer`` are what the caller scores by (a score rule's method, a grouping source's ``column`` and ``layer``); where one is
    not given the configuration's own is derived. A parameter the ``step`` resolved (``input``, ``clip``, ``down_weight``, ``bins``,
    ``controls``, ``seed``, ``detect_above``) is the step's; one it did not is the configuration's, cleaned as ``normalizeOptions`` does.
    """
    step = step or {}
    up = _names(config.get("genes"))
    taken = set(up)
    down = [n for n in _names(config.get("down")) if n not in taken]

    def pick(key):
        return (True, step[key]) if key in step else (True, config[key]) if key in config else (False, None)

    def clean_clip():
        present, value = pick("clip")
        return DEFAULT_CLIP if not present else None if value is None else value if _is_number(value) and _double(value) > 0 else DEFAULT_CLIP

    def clean_seed():
        value = pick("seed")[1]
        return int(_double(value)) if _is_integer(value) and _double(value) >= 0 else None   # 2^63 - 1 reads as 2^63: the route refuses it (bad_seed)

    def clean_threshold():
        value = pick("detect_above")[1]
        return value if _is_number(value) and _double(value) >= 0 else 0

    def clean_whole(key, fallback, bounds):
        return _whole(step.get(key, config.get(key)), fallback, bounds)

    down_weight = step.get("down_weight", config.get("down_weight"))
    given = step.get("input") if isinstance(step.get("input"), str) and step.get("input") else None
    return {
        "genes": up, "down": down,
        "input": layer or given or _input_of(config), "method": method or _method_of(config),
        "clip": clean_clip(), "seed": clean_seed(),
        "bins": clean_whole("bins", DEFAULT_BINS, BINS_RANGE), "controls": clean_whole("controls", DEFAULT_CONTROLS, CONTROLS_RANGE),
        "detect_above": clean_threshold(), "version": gene_score.ALGORITHM_VERSION,
        "down_weight": down_weight if down_weight in gene_score.DOWN_WEIGHTS else gene_score.DEFAULT_DOWN_WEIGHT,
    }
