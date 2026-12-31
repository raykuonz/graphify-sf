"""Read-only orphan component analysis over an existing graph.json."""

from __future__ import annotations

import json
from collections import defaultdict

import networkx as nx

# Exact sf_type strings emitted by graphify_sf/extract/* for the default report scope:
# Apex classes, custom fields, flows, validation rules, LWC bundles, Aura bundles, permission sets.
# Entry-point and container types (ApexTrigger, CustomObject, DigitalExperience*, OmniStudio*, etc.)
# are excluded by default.
DEFAULT_ORPHAN_TYPES: frozenset[str] = frozenset(
    {
        "ApexClass",
        "CustomField",
        "Flow",
        "ValidationRule",
        "LWCComponent",
        "AuraComponent",
        "PermissionSet",
    }
)

# Method sub-nodes are never reported as orphans: the parent class/component is the report unit,
# and calls landing on a method propagate upward through ``contains`` edges.
_METHOD_SF_TYPES: frozenset[str] = frozenset(
    {
        "ApexMethod",
        "LWCMethod",
        "AuraControllerMethod",
        "AuraHelperMethod",
    }
)


def is_stub_node(data: dict) -> bool:
    """Return True if *data* represents an auto-generated stub for metadata absent from the repo."""
    return bool(data.get("stub"))


def find_orphans(
    G: nx.Graph,
    *,
    types: set[str] | frozenset[str] | None = None,
    include_all: bool = False,
) -> dict:
    """Return a deterministic orphan report dict for *G*.

    Definition:
    - An edge counts as direct use of its target if it points to the node, originates from a real
      (non-stub) node, is not a self-loop, and its ``relation`` is not ``contains``.
    - A node is in use if it has direct use, or is the parent of an in-use child through
      ``contains`` edges (propagated recursively upward).
    - Stub nodes and method sub-nodes are never counted in scope or reported.
    """
    is_directed = G.is_directed()
    contains_parents: dict[str, set[str]] = defaultdict(set)
    in_use: set[str] = set()

    for u, v, data in G.edges(data=True):
        if is_directed:
            src, tgt = u, v
        else:
            src = data.get("_src", u)
            tgt = data.get("_tgt", v)

        if src == tgt or src not in G.nodes or tgt not in G.nodes:
            continue

        if data.get("relation") == "contains":
            contains_parents[tgt].add(src)
        elif not is_stub_node(G.nodes[src]):
            in_use.add(tgt)

    # Child-use propagation through ``contains`` edges (worklist avoids recursion/cycle issues).
    worklist = list(in_use)
    while worklist:
        child = worklist.pop()
        for parent in contains_parents.get(child, ()):
            if parent not in in_use:
                in_use.add(parent)
                worklist.append(parent)

    allowed_types: set[str] | frozenset[str] | None
    if types is not None:
        allowed_types = set(types)
    elif include_all:
        allowed_types = None
    else:
        allowed_types = DEFAULT_ORPHAN_TYPES

    nodes_in_scope = 0
    orphan_rows: list[tuple[str, str, str, str]] = []

    for nid, data in G.nodes(data=True):
        if is_stub_node(data):
            continue
        sf_type = data.get("sf_type") or "unknown"
        if sf_type in _METHOD_SF_TYPES:
            continue
        if allowed_types is not None and sf_type not in allowed_types:
            continue

        nodes_in_scope += 1
        if nid not in in_use:
            label = data.get("label") or str(nid)
            source_file = data.get("source_file") or ""
            orphan_rows.append((sf_type, label, str(nid), source_file))

    orphan_rows.sort(key=lambda row: (row[0], row[1], row[2], row[3]))

    by_type: dict[str, int] = {}
    orphans: list[dict[str, str]] = []
    for sf_type, label, _nid, source_file in orphan_rows:
        by_type[sf_type] = by_type.get(sf_type, 0) + 1
        orphans.append({"name": label, "sf_type": sf_type, "file": source_file})

    return {
        "summary": {
            "nodes_in_scope": nodes_in_scope,
            "orphans": len(orphans),
        },
        "by_type": by_type,
        "orphans": orphans,
    }


def format_orphans_text(report: dict, *, limit: int | None = None) -> str:
    """Format an orphan report dict for human-readable stdout."""
    summary = report["summary"]
    lines = [f"Orphans: {summary['orphans']} of {summary['nodes_in_scope']} nodes in scope"]

    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for item in report["orphans"]:
        grouped[item["sf_type"]].append(item)

    for sf_type in sorted(report["by_type"]):
        count = report["by_type"][sf_type]
        lines.append("")
        lines.append(f"{sf_type} ({count})")
        rows = grouped[sf_type][:limit] if limit is not None else grouped[sf_type]
        for item in rows:
            lines.append(f"  {item['name']}")

    return "\n".join(lines)


def format_orphans_json(report: dict) -> str:
    """Format an orphan report dict as deterministic JSON."""
    return json.dumps(report, indent=2)
