"""Panel and outbound keys: which panels a user may open, and which external
hosts the browser may contact for them.

``panel.<type>.enabled`` is declared for every entry of
``static/js/panels/panel-types.json`` (the panel registry the client reads), so
a new panel type gets its switch without a line here, once it is released: an entry with
``"released": false`` (registered, not offered) or ``"reserved": true`` (an id kept free) has no switch yet.
The Gene Set Analysis
panel is the one panel that sends data out: its keys say how (``external_requests``),
to whom (``services``, ``species_search``) and whether it links out (``links``).
``outbound.allow_external`` is the "Gene Set Analysis: no external services" switch (it does not
govern remote datasets, ``feature.remote_stores``). The hosts these
keys allow become the page's Content-Security-Policy (``csp.py``), which is
what holds even against a modified client. See docs/design/policy-registry.md.
"""
import json
from typing import Any, Dict, List
from urllib.parse import urlsplit

from ...utils import paths
from .registry import Key, REGISTRY, declare, policy_guide
from .resolver import config_lookup
from .types import _HOST, BAD_CHOICE, BAD_TYPE, Bool, Enum, PolicyValueError, Subset

GENE_SET = "gene-set"

#: the host the STRING adapters call when integrations.string_db.base_url says nothing
STRING_DEFAULT_BASE_URL = "https://version-12-5.string-db.org/api"
#: ``panel.gene-set.species_search``: where a typed species name goes (species.js remoteSpeciesSearch)
SPECIES_HOSTS = ("api.ncbi.nlm.nih.gov", "www.ebi.ac.uk")
#: keep in step with ``ADAPTERS`` in static/js/panels/gene-set-utilities/services/index.js
#: and the ``provider.host`` of each (tests/js/outbound-hosts.test.mjs compares the two).
#: ``host`` None: the configured STRING base URL.
GENE_SET_SERVICES = (
    {"id": "string-enrichment", "label": "STRING enrichment", "host": None},
    {"id": "string-network", "label": "STRING network", "host": None},
    {"id": "string-partners", "label": "STRING partners", "host": None},
    {"id": "gprofiler-gost", "label": "g:Profiler", "host": "biit.cs.ut.ee"},
    {"id": "mygene-mapping", "label": "MyGene.info mapping", "host": "mygene.info"},
    {"id": "mygene-card", "label": "MyGene.info gene card", "host": "mygene.info"},
    {"id": "hpa", "label": "Human Protein Atlas", "host": "www.proteinatlas.org"},
    {"id": "enrichr", "label": "Enrichr", "host": "maayanlab.cloud"},
    {"id": "reactome", "label": "Reactome", "host": "reactome.org"},
)
#: services that keep the gene list where others can read it (their adapters' ``privacy``):
#: off by default on a hosted server
PUBLISHING_SERVICES = ("enrichr", "reactome")
EXTERNAL_REQUESTS = ("on", "ask", "off", "none")


def panel_types() -> List[Dict[str, Any]]:
    """The entries of panels/panel-types.json."""
    path = paths.frontend_dir("static") / "js" / "panels" / "panel-types.json"
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def string_host(config) -> str:
    """The host of ``integrations.string_db.base_url``. The client uses STRING's
    versioned host unless the URL is https (config.js readIntegrations), and so
    does this; any valid host name is taken, a mirror without a dot included."""
    for url in (config_lookup(config or {}, "integrations.string_db.base_url")[1], STRING_DEFAULT_BASE_URL):
        if isinstance(url, str) and url.startswith("https://"):
            try:
                host = urlsplit(url).netloc.lower()
            except ValueError:
                continue
            if "@" not in host and _HOST.match(host):
                return host
    return urlsplit(STRING_DEFAULT_BASE_URL).netloc


def service_hosts(ids, config) -> List[str]:
    hosts: List[str] = []
    for service in GENE_SET_SERVICES:
        if service["id"] in ids:
            host = service["host"] or string_host(config)
            if host not in hosts:
                hosts.append(host)
    return hosts


class ServiceSubset(Subset):
    """A subset of the adapter ids. The YAML has always also taken service
    names (``string`` for every ``string-*`` adapter); they are expanded."""

    def validate(self, value):
        if not isinstance(value, (list, tuple)):
            raise PolicyValueError(BAD_TYPE, "expected a list")
        ids: List[str] = []
        for item in value:
            if not isinstance(item, str):
                raise PolicyValueError(BAD_TYPE, "expected ids")
            matched = [i for i in self.ids if i == item or i.split("-")[0] == item]
            if not matched:
                raise PolicyValueError(BAD_CHOICE, f"{item!r} is not one of " + ", ".join(self.ids))
            ids.extend(i for i in matched if i not in ids)
        return self._order(ids)


class ExternalRequests(Enum):
    """``on > ask > off > none``, read as the client reads the YAML: trimmed and
    lower-case, and a bare YAML ``on``/``off`` (a boolean) as the word."""

    def validate(self, value):
        return super().validate(value.strip().lower() if isinstance(value, str) else value)


def _default_services(config) -> List[str]:
    """Everything on a single-user server (today's set); on a hosted one, without
    the services that publish the gene list (an operator decision)."""
    from ...core.remote import hosted_reasons
    hosted = bool(hosted_reasons(config or {}))
    return [s["id"] for s in GENE_SET_SERVICES if not (hosted and s["id"] in PUBLISHING_SERVICES)]


def _listed_default(panel_type: str):
    """The default of ``panel.<type>.enabled``: on, unless the operator's own
    ``ui.enabled_panel_types`` list is set and leaves the type out. A value set for
    the key itself (the YAML, the admin page, a user) always decides instead."""
    def default(config) -> bool:
        found, listed = config_lookup(config or {}, "ui.enabled_panel_types")
        if found and isinstance(listed, (list, tuple)) and listed:
            return panel_type in listed
        return True
    return default


def _declare_panel_keys() -> None:
    for entry in panel_types():
        if entry.get("reserved") or entry.get("released") is False:
            continue
        declare(Key(
            name=f"panel.{entry['type']}.enabled", type=Bool(), default=_listed_default(entry["type"]), scope="user",
            combine="restrict",
            description=f"Whether users may open the {entry.get('label', entry['type'])} panel. On by default, or off when the "
                        "server's own ui.enabled_panel_types list leaves it out. Off removes it from the panel menu and from every "
                        "button that makes one; a saved panel set or link that holds one opens a placeholder and keeps the panel's settings.",
            area="panels", guide=policy_guide(f"panel.{entry['type']}.enabled"),
            label=f"{entry.get('label', entry['type'])} panel"))


def _declare_outbound_keys() -> None:
    declare(Key(
        name="outbound.allow_external", type=Bool(), default=True, scope="user", combine="restrict", area="outbound",
        guide=policy_guide("outbound.allow_external"), label="Gene Set: no external services",
        description="Whether Gene Set Analysis may contact hosts outside this server. On by default. Off is the \"Gene Set Analysis: "
                    "no external services\" switch: it forces every outbound setting to its no-outbound value. It does not affect "
                    "remote datasets, which are set under Data sources."))
    gate = ("panel.gene-set.enabled", "panel.gene-set.external_requests")
    declare(Key(
        name="panel.gene-set.external_requests", type=ExternalRequests(list(EXTERNAL_REQUESTS), off=["off", "none"],
                                                                   aliases={True: "on", False: "off"}),
        default="ask", scope="user", combine="restrict", area="outbound", config_path="integrations.external_requests",
        guide=policy_guide("panel.gene-set.external_requests"), label="Gene Set: sending gene ids",
        description="Whether Gene Set Analysis may send the selected gene ids to external services. on: without asking; ask (the "
                    "default): the user is asked first; off: never, its links still work; none: never, and the links are removed. "
                    "The narrowest value of config, admin and user applies."))
    declare(Key(
        name="panel.gene-set.services", type=ServiceSubset([{"id": s["id"], "label": s["label"]} for s in GENE_SET_SERVICES]),
        default=_default_services, scope="user", combine="restrict", area="outbound", gated_by=gate,
        config_path="integrations.gene_set.services",
        outbound_hosts=lambda value, config: service_hosts(value, config),
        guide=policy_guide("panel.gene-set.services"), label="Gene Set: outside services",
        description="The external services Gene Set Analysis offers. Each one sends the selected gene ids to its own host, and the "
                    "page may contact only the hosts of the services listed. Default: all of them, except Enrichr and Reactome on a "
                    "hosted server, which keep the gene lists they receive where others can read them."))
    declare(Key(
        name="panel.gene-set.species_search", type=Bool(), default=True, scope="user", combine="restrict",
        area="outbound", gated_by=gate, outbound_hosts=lambda value, config: list(SPECIES_HOSTS) if value else [],
        guide=policy_guide("panel.gene-set.species_search"), label="Gene Set: species lookup",
        description="Whether a typed species name may be looked up at NCBI Taxonomy and the ENA. No gene ids are sent. On by default."))
    declare(Key(
        name="panel.gene-set.links", type=Bool(), default=True, scope="user", combine="restrict", area="outbound",
        guide=policy_guide("panel.gene-set.links"), label="Gene Set: links to gene databases",
        description="Whether Gene Set Analysis offers links that open third-party sites by a click. On by default. Off removes the "
                    "links, because the browser cannot be stopped from navigating once one is clicked."))


def _no_external_hosts(values: Dict[str, Any]) -> Dict[str, Any]:
    """``outbound.allow_external`` false forces every outbound key to its no-outbound
    value, and ``external_requests: none`` is the same without the switch."""
    forced: Dict[str, Any] = {}
    if values.get("outbound.allow_external") is False:
        forced["panel.gene-set.external_requests"] = "none"
    if forced.get("panel.gene-set.external_requests", values.get("panel.gene-set.external_requests")) == "none":
        forced.update({"panel.gene-set.services": [], "panel.gene-set.species_search": False,
                       "panel.gene-set.links": False})
    return forced


_declare_panel_keys()
_declare_outbound_keys()
REGISTRY.constrain(_no_external_hosts)
