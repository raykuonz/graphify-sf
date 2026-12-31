"""Read-only impact traversal and graph diff analysis over graph.json.

``bfs_impact`` is the shared bounded, direction-aware BFS traversal used by both
the CLI ``graphify-sf impact`` command and the MCP ``bfs_impact`` tool in
``graphify_sf.serve``.
"""

from __future__ import annotations

import json
from collections import defaultdict, deque

import networkx as nx

from graphify_sf.build import edge_datas

VALID_DIRECTIONS: tuple[str, ...] = ("reverse", "forward", "both")


def find_node(G: nx.Graph, label: str) -> str | None:
    """Find the best-matching node id for *label* (case-insensitive exact match, then shortest substring)."""
    q = label.lower()
    candidates: list[tuple[int, str, str]] = []
    for nid, data in G.nodes(data=True):
        lbl = str(data.get("label", nid)).lower()
        if lbl == q:
            return nid
        if q in lbl:
            candidates.append((len(lbl), lbl, str(nid)))
    if candidates:
        return min(candidates)[2]
    return None


def _qualifying_edges(
    G: nx.Graph,
    u: str,
    *,
    direction: str,
    relation_filter: str | None,
    include_inferred: bool,
):
    """Yield ``(neighbor, relation, confidence)`` for every qualifying parallel edge incident to *u*."""
    if G.is_directed():
        pairs: list[tuple[str, str]] = []
        if direction in ("forward", "both"):
            pairs.extend((u, nb) for nb in G.successors(u))
        if direction in ("reverse", "both"):
            pairs.extend((nb, u) for nb in G.predecessors(u))
        for src, tgt in pairs:
            nb = tgt if src == u else src
            for edata in edge_datas(G, src, tgt):
                conf = edata.get("confidence", "EXTRACTED") or "EXTRACTED"
                if not include_inferred and conf != "EXTRACTED":
                    continue
                rel = edata.get("relation", "")
                if relation_filter and rel.lower() != relation_filter:
                    continue
                yield nb, rel, conf
        return

    # Pre-0.4 undirected graphs carry logical orientation on ``_src`` / ``_tgt``.
    for nb in G.neighbors(u):
        for edata in edge_datas(G, u, nb):
            src = edata.get("_src")
            tgt = edata.get("_tgt")
            if direction == "forward" and src is not None and src != u:
                continue
            if direction == "reverse" and tgt is not None and tgt != u:
                continue
            conf = edata.get("confidence", "EXTRACTED") or "EXTRACTED"
            if not include_inferred and conf != "EXTRACTED":
                continue
            rel = edata.get("relation", "")
            if relation_filter and rel.lower() != relation_filter:
                continue
            yield nb, rel, conf


def bfs_impact(
    G: nx.Graph,
    start_nid: str,
    *,
    direction: str = "forward",
    max_depth: int = 3,
    relation_filter: str | None = None,
    include_inferred: bool = False,
) -> dict[str, dict]:
    """Bounded, direction-aware BFS traversal from *start_nid*.

    Forward walks successors (things *start_nid* points at), reverse walks
    predecessors (things that point at *start_nid*), and both unions the two per
    hop. Reads ALL parallel edges per hop via ``edge_datas``, filters to
    ``EXTRACTED`` edges unless *include_inferred* is True, and optionally filters
    by *relation_filter* (case-insensitive).

    Returns ``{node_id: {"edges": [(relation, confidence), ...], "depth": int}}``.
    The starting node is never included in the result.
    """
    norm_rel = (relation_filter or "").strip().lower() or None

    impacted: dict[str, dict] = {}
    visited: set[str] = {start_nid}
    queue: deque[tuple[str, int]] = deque([(start_nid, 0)])

    while queue:
        cur, depth = queue.popleft()
        if depth >= max_depth:
            continue
        for nb, rel, conf in _qualifying_edges(
            G,
            cur,
            direction=direction,
            relation_filter=norm_rel,
            include_inferred=include_inferred,
        ):
            if nb == start_nid:
                continue
            if nb not in impacted:
                impacted[nb] = {"edges": [], "depth": depth + 1}
            if depth + 1 == impacted[nb]["depth"]:
                impacted[nb]["edges"].append((rel, conf))
            if nb not in visited:
                visited.add(nb)
                queue.append((nb, depth + 1))

    return impacted


def analyze_impact(
    G: nx.Graph,
    start_nid: str,
    *,
    direction: str = "reverse",
    depth: int = 3,
    relation: str | None = None,
    include_inferred: bool = False,
) -> dict:
    """Build a deterministic CLI impact report dict for *start_nid*."""
    impacted = bfs_impact(
        G,
        start_nid,
        direction=direction,
        max_depth=depth,
        relation_filter=relation,
        include_inferred=include_inferred,
    )

    nodes: list[dict[str, str | int]] = []
    for nid, meta in impacted.items():
        data = G.nodes[nid]
        nodes.append(
            {
                "name": str(data.get("label") or nid),
                "sf_type": str(data.get("sf_type") or "unknown"),
                "distance": int(meta["depth"]),
            }
        )
    nodes.sort(key=lambda item: (item["distance"], item["name"], item["sf_type"]))

    source_name = str(G.nodes[start_nid].get("label") or start_nid)
    return {
        "source": source_name,
        "direction": direction,
        "depth": depth,
        "nodes": nodes,
    }


def format_impact_text(report: dict) -> str:
    """Format an impact report dict for human-readable stdout."""
    nodes = report["nodes"]
    lines = [f"Impact of {report['source']} ({report['direction']}, depth {report['depth']}): {len(nodes)} nodes"]

    grouped: dict[str, list[dict[str, str | int]]] = defaultdict(list)
    for item in nodes:
        grouped[str(item["sf_type"])].append(item)

    for sf_type in sorted(grouped):
        rows = sorted(grouped[sf_type], key=lambda r: (r["distance"], r["name"]))
        lines.append("")
        lines.append(f"{sf_type} ({len(rows)})")
        for item in rows:
            lines.append(f"  {item['name']} (distance {item['distance']})")

    return "\n".join(lines)


def format_impact_json(report: dict) -> str:
    """Format an impact report dict as deterministic JSON."""
    return json.dumps(report, indent=2)


# ---------------------------------------------------------------------------
# Graph diff
# ---------------------------------------------------------------------------


def _node_keys(G: nx.Graph) -> set[tuple[str, str]]:
    """Return the set of ``(sf_type, name)`` node identities in *G*."""
    keys: set[tuple[str, str]] = set()
    for nid, data in G.nodes(data=True):
        sf_type = str(data.get("sf_type") or "unknown")
        name = str(data.get("label") or nid)
        keys.add((sf_type, name))
    return keys


def _edge_keys(G: nx.Graph) -> set[tuple[str, str, str]]:
    """Return the set of ``(source_name, target_name, relation)`` edge identities in *G*."""
    is_directed = G.is_directed()
    keys: set[tuple[str, str, str]] = set()
    for u, v, data in G.edges(data=True):
        if is_directed:
            src, tgt = u, v
        else:
            src = data.get("_src", u)
            tgt = data.get("_tgt", v)
        src_name = str(G.nodes[src].get("label") or src) if src in G.nodes else str(src)
        tgt_name = str(G.nodes[tgt].get("label") or tgt) if tgt in G.nodes else str(tgt)
        relation = str(data.get("relation") or "")
        keys.add((src_name, tgt_name, relation))
    return keys


def diff_graphs(base_G: nx.Graph, head_G: nx.Graph) -> dict:
    """Return a deterministic diff dict comparing *base_G* to *head_G*."""
    base_nodes = _node_keys(base_G)
    head_nodes = _node_keys(head_G)
    base_edges = _edge_keys(base_G)
    head_edges = _edge_keys(head_G)

    nodes_added = [{"name": name, "sf_type": sf_type} for sf_type, name in sorted(head_nodes - base_nodes)]
    nodes_removed = [{"name": name, "sf_type": sf_type} for sf_type, name in sorted(base_nodes - head_nodes)]
    edges_added = [
        {"source": src, "target": tgt, "relation": rel}
        for src, tgt, rel in sorted(head_edges - base_edges, key=lambda e: (e[2], e[0], e[1]))
    ]
    edges_removed = [
        {"source": src, "target": tgt, "relation": rel}
        for src, tgt, rel in sorted(base_edges - head_edges, key=lambda e: (e[2], e[0], e[1]))
    ]

    return {
        "nodes_added": nodes_added,
        "nodes_removed": nodes_removed,
        "edges_added": edges_added,
        "edges_removed": edges_removed,
    }


def has_diff_changes(report: dict) -> bool:
    """Return True if *report* contains any added or removed node or edge."""
    return bool(report["nodes_added"] or report["nodes_removed"] or report["edges_added"] or report["edges_removed"])


def format_diff_text(report: dict) -> str:
    """Format a diff report dict for human-readable stdout."""
    na = report["nodes_added"]
    nr = report["nodes_removed"]
    ea = report["edges_added"]
    er = report["edges_removed"]

    if not has_diff_changes(report):
        return "Diff: +0/-0 nodes, +0/-0 edges (no changes)"

    lines = [f"Diff: +{len(na)}/-{len(nr)} nodes, +{len(ea)}/-{len(er)} edges"]

    def _append_node_section(title: str, items: list[dict], prefix: str) -> None:
        if not items:
            return
        lines.append("")
        lines.append(f"{title} ({len(items)})")
        grouped: dict[str, list[str]] = defaultdict(list)
        for item in items:
            grouped[item["sf_type"]].append(item["name"])
        for sf_type in sorted(grouped):
            names = sorted(grouped[sf_type])
            lines.append(f"  {sf_type} ({len(names)})")
            for name in names:
                lines.append(f"    {prefix} {name}")

    def _append_edge_section(title: str, items: list[dict], prefix: str) -> None:
        if not items:
            return
        lines.append("")
        lines.append(f"{title} ({len(items)})")
        grouped: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for item in items:
            grouped[item["relation"]].append((item["source"], item["target"]))
        for rel in sorted(grouped):
            pairs = sorted(grouped[rel])
            lines.append(f"  {rel} ({len(pairs)})")
            for src, tgt in pairs:
                lines.append(f"    {prefix} {src} -> {tgt}")

    _append_node_section("Nodes added", na, "+")
    _append_node_section("Nodes removed", nr, "-")
    _append_edge_section("Edges added", ea, "+")
    _append_edge_section("Edges removed", er, "-")

    return "\n".join(lines)


def format_diff_json(report: dict) -> str:
    """Format a diff report dict as deterministic JSON."""
    return json.dumps(report, indent=2)
