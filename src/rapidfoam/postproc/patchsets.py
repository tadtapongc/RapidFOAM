"""Boundary patches that belong to the wind-tunnel domain, not the body.

Shared by the checkMesh verdict (open-patch detection) and the layer-field
first-layer coverage (wetted-body aggregate) so the two consumers cannot drift
apart. A patch counts as a domain boundary when its name is a known domain
patch or starts with a domain prefix (so a renamed ``inlet_2`` still counts).

The rule itself lives in the runtime kernel ``rapidfoam.runtime.layer_summary``,
which also runs on the cluster to summarise layer coverage, so it has one copy.
"""

from __future__ import annotations

from rapidfoam.runtime.layer_summary import DOMAIN_PATCHES, DOMAIN_PREFIXES, is_domain_patch

__all__ = ["DOMAIN_PATCHES", "DOMAIN_PREFIXES", "is_domain_patch"]
