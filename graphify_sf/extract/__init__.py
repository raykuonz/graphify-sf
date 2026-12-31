"""Main extraction coordinator for graphify-sf.

Two-pass pipeline:
  Pass 1: per-file structural extraction (optionally parallel)
  Pass 2: cross-file reference resolution (EXTRACTED → INFERRED if target unknown)
"""

from __future__ import annotations

import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

from .agentforce import (
    extract_ai_authoring_bundle,
    extract_bot,
    extract_bot_version,
    extract_gen_ai_function,
    extract_gen_ai_planner_bundle,
    extract_gen_ai_plugin,
    extract_prompt_template,
)
from .apex import extract_apex_class, extract_apex_trigger
from .aura import extract_aura_bundle
from .automation import extract_approval_process, extract_generic_automation, extract_workflow
from .config import (
    extract_auth_provider,
    extract_cors_origin,
    extract_csp_trusted_site,
    extract_custom_app,
    extract_custom_labels,
    extract_custom_metadata_record,
    extract_custom_tab,
    extract_external_data_source,
    extract_external_service,
    extract_flexipage,
    extract_generic_config,
    extract_named_credential,
    extract_quick_action,
    extract_remote_site_setting,
    extract_static_resource,
)
from .connector import (
    extract_custom_permission,
    extract_email_template,
    extract_external_credential,
    extract_lightning_message_channel,
    resolve_connectors,
)
from .doc import extract_doc_file
from .events import (
    extract_gen_ai_prompt_template,
    extract_platform_event_channel,
    extract_platform_event_channel_member,
    resolve_platform_events,
)
from .experience import (
    extract_digital_experience_bundle,
    extract_digital_experience_config,
    extract_experience_json,
    extract_site_meta,
    is_aura_experience_json,
    is_lwr_content_json,
    resolve_experience_aura,
    resolve_experience_lwr,
)
from .flow import extract_flow
from .layout import extract_layout
from .lwc import extract_lwc_bundle
from .object import (
    extract_child_object,
    extract_custom_field,
    extract_custom_object,
    extract_field_set,
    extract_global_value_set,
)
from .omnistudio import (
    extract_omni_data_transform,
    extract_omni_integration_procedure,
    extract_omni_script,
    extract_omni_ui_card,
    resolve_omnistudio,
)
from .profile import extract_permset, extract_profile
from .reporting import (
    extract_dashboard,
    extract_installed_package,
    extract_report,
    extract_report_type,
)
from .rules import extract_duplicate_rule, extract_matching_rule, extract_restriction_rule
from .service_cloud import (
    extract_entitlement_process,
    extract_milestone_type,
    extract_platform_event_subscriber_config,
    extract_service_channel,
    extract_service_presence_status,
    extract_skill,
    resolve_service_cloud,
)
from .sharing import extract_sharing_rules, extract_sharing_set
from .translations import extract_translations, resolve_translations
from .visualforce import extract_vf_component, extract_vf_page

# F2: detect managed-package namespace prefix (e.g. "npsp__Name" → namespace="npsp")
_NS_PREFIX_RE = re.compile(r"^([A-Za-z][A-Za-z0-9]*)__")

# sf_types that represent document structure rather than real SF components. When
# a doc mention's label collides with one of these, a genuine SF component is
# preferred during cross-reference resolution.
_DOC_SF_TYPES = frozenset({"Document", "DocumentSection"})

# Multiplier applied to a mention's base confidence_score when its label remains
# ambiguous after preferring non-document candidates (several real SF components
# share the label). 0.6 * 0.67 ≈ 0.4, consistent with the codebase's 0.1-step
# confidence scale, keeping the ambiguous edge visible but low-confidence.
_AMBIGUOUS_MENTION_PENALTY = 0.67

# ---------------------------------------------------------------------------
# Compound-suffix dispatch table — longest suffix wins
# ---------------------------------------------------------------------------
_DISPATCH: dict[str, object] = {
    # Automation
    ".flow-meta.xml": extract_flow,
    ".workflow-meta.xml": extract_workflow,
    ".approvalProcess-meta.xml": extract_approval_process,
    ".escalationRules-meta.xml": extract_generic_automation,
    ".assignmentRules-meta.xml": extract_generic_automation,
    ".autoResponseRules-meta.xml": extract_generic_automation,
    # Object model
    ".object-meta.xml": extract_custom_object,
    ".field-meta.xml": extract_custom_field,
    ".validationRule-meta.xml": extract_child_object,
    ".recordType-meta.xml": extract_child_object,
    ".listView-meta.xml": extract_child_object,
    ".compactLayout-meta.xml": extract_child_object,
    ".businessProcess-meta.xml": extract_child_object,  # E2: creates node for RecordType ref target
    ".fieldSet-meta.xml": extract_field_set,  # E1
    ".globalValueSet-meta.xml": extract_global_value_set,  # E1
    # UI
    ".layout-meta.xml": extract_layout,
    ".flexipage-meta.xml": extract_flexipage,
    # Security
    ".profile-meta.xml": extract_profile,
    ".permissionset-meta.xml": extract_permset,
    ".permissionsetgroup-meta.xml": extract_permset,
    # Config
    ".labels-meta.xml": extract_custom_labels,
    ".md-meta.xml": extract_custom_metadata_record,
    ".namedCredential-meta.xml": extract_named_credential,
    ".externalService-meta.xml": extract_external_service,  # legacy alias
    ".externalServiceRegistration-meta.xml": extract_external_service,
    ".settings-meta.xml": extract_generic_config,
    ".connectedApp-meta.xml": extract_generic_config,
    ".app-meta.xml": extract_custom_app,  # D3: CustomApplication with contains edges
    ".tab-meta.xml": extract_custom_tab,  # D3: CustomTab with references edges
    ".testSuite-meta.xml": extract_generic_config,
    ".remoteSite-meta.xml": extract_remote_site_setting,  # A3: old alias
    ".remoteSiteSetting-meta.xml": extract_remote_site_setting,  # A3: correct extension
    ".externalDataSource-meta.xml": extract_external_data_source,  # A4
    ".authprovider-meta.xml": extract_auth_provider,  # A7
    ".cspTrustedSite-meta.xml": extract_csp_trusted_site,  # A7
    ".corsWhitelistOrigins-meta.xml": extract_cors_origin,  # A7
    ".sharingRules-meta.xml": extract_sharing_rules,  # B2
    ".sharingSet-meta.xml": extract_sharing_set,  # B2
    ".restrictionRule-meta.xml": extract_restriction_rule,  # B5
    ".duplicateRule-meta.xml": extract_duplicate_rule,  # B5
    ".matchingRule-meta.xml": extract_matching_rule,  # B5
    ".resource-meta.xml": extract_static_resource,  # D3: StaticResource
    ".quickAction-meta.xml": extract_quick_action,  # D3: QuickAction
    # Reporting (F1)
    ".report-meta.xml": extract_report,
    ".dashboard-meta.xml": extract_dashboard,
    ".reportType-meta.xml": extract_report_type,
    # Packaging (F2)
    ".installedPackage-meta.xml": extract_installed_package,
    ".role-meta.xml": extract_generic_config,
    ".site-meta.xml": extract_site_meta,
    ".network-meta.xml": extract_generic_config,
    ".digitalExperience-meta.xml": extract_digital_experience_bundle,
    ".digitalExperienceConfig-meta.xml": extract_digital_experience_config,
    ".json": extract_experience_json,
    # Agentforce
    ".bot-meta.xml": extract_bot,
    ".botVersion-meta.xml": extract_bot_version,
    ".genAiPlugin-meta.xml": extract_gen_ai_plugin,
    ".genAiFunction-meta.xml": extract_gen_ai_function,
    ".genAiPlannerBundle-meta.xml": extract_gen_ai_planner_bundle,
    ".aiAuthoringBundle-meta.xml": extract_ai_authoring_bundle,
    ".promptTemplate-meta.xml": extract_prompt_template,
    # OmniStudio
    ".os-meta.xml": extract_omni_script,
    ".oip-meta.xml": extract_omni_integration_procedure,
    ".ouc-meta.xml": extract_omni_ui_card,
    ".rpt-meta.xml": extract_omni_data_transform,
    # Connector metadata (IT-0703)
    ".messageChannel-meta.xml": extract_lightning_message_channel,
    ".customPermission-meta.xml": extract_custom_permission,
    ".externalCredential-meta.xml": extract_external_credential,
    ".email-meta.xml": extract_email_template,
    # Platform event channels & Agentforce prompt templates (IT-0707)
    ".platformEventChannel-meta.xml": extract_platform_event_channel,
    ".platformEventChannelMember-meta.xml": extract_platform_event_channel_member,
    ".genAiPromptTemplate-meta.xml": extract_gen_ai_prompt_template,
    # Translations (IT-0709)
    ".translation-meta.xml": extract_translations,
    # Service Cloud routing & entitlements (IT-0710)
    ".serviceChannel-meta.xml": extract_service_channel,
    ".servicePresenceStatus-meta.xml": extract_service_presence_status,
    ".skill-meta.xml": extract_skill,
    ".entitlementProcess-meta.xml": extract_entitlement_process,
    ".milestoneType-meta.xml": extract_milestone_type,
    ".platformEventSubscriberConfig-meta.xml": extract_platform_event_subscriber_config,
    # Simple extensions
    ".cls": extract_apex_class,
    ".trigger": extract_apex_trigger,
    ".page": extract_vf_page,
    ".component": extract_vf_component,
}


def _compound_suffix(path: Path) -> str:
    """Return the longest matching compound suffix for this path."""
    suffixes = path.suffixes
    for i in range(len(suffixes), 0, -1):
        key = "".join(suffixes[-i:])
        if key in _DISPATCH:
            return key
    # Try simple suffix
    key = path.suffix
    if key in _DISPATCH:
        return key
    return ""


def _extract_file(path: Path) -> dict:
    """Dispatch to the right extractor for a single file."""
    key = _compound_suffix(Path(path))
    if key and key in _DISPATCH:
        try:
            return _DISPATCH[key](Path(path))
        except Exception as exc:
            print(f"[graphify-sf] WARNING: extraction failed for {path}: {exc}", file=sys.stderr)
            return {"nodes": [], "edges": [], "_failed": True}
    return {"nodes": [], "edges": []}


# Endpoint-like targets for which a missing entity gets a stub node: id prefix -> (sf_type, file_type).
_ENDPOINT_STUBS = {
    "namedcredential_": ("NamedCredential", "config"),
    "externalservice_": ("ExternalService", "config"),
}


_PREFIX_ONLY_REASONS = frozenset({"dynamic_suffix", "non_final_static"})


def _compose_external_service_callouts(nodes: list, edges: list) -> dict[str, int]:
    """Connect Flow callouts to the Named Credential behind the External Service they invoke.

    A Flow ``externalService`` action names only the service (``Service.operation``); the credential is stated by
    the service's registration (its ``uses`` edge). Both links are facts in the source, so the composed
    ``Flow --makes_callout--> NamedCredential`` edge is EXTRACTED and records the service it went through in
    ``via_external_service``. The Flow -> service edge is kept (two hops stay visible).

    Returns, per Flow source file, the number of call sites that could not be composed (the service is not in the
    repo, a registration names no credential or several, or registrations disagree), so the coverage ledger counts them as
    unresolved. Runs before ``_stub_missing_endpoints`` so a credential missing from the repo still gets a stub.
    """
    # service id -> {registration file -> credential ids it names}. A service id can come from several files (a legacy
    # and a current suffix, two package directories); the edge is composed only when every real registration file
    # for the id names exactly one credential and they all name the same one.
    registrations: dict[str, dict[str, set[str]]] = {}
    labels: dict[str, str] = {}
    for node in nodes:
        if node.get("sf_type") == "ExternalService" and not node.get("stub"):
            registrations.setdefault(node["id"], {}).setdefault(node.get("source_file") or "", set())
            labels.setdefault(node["id"], node.get("label") or node["id"][len("externalservice_") :])
    for edge in edges:
        src, tgt = edge.get("source", ""), edge.get("target", "")
        if edge.get("relation") == "uses" and tgt.startswith("namedcredential_") and src in registrations:
            registrations[src].setdefault(edge.get("source_file") or "", set()).add(tgt)

    def _credential(svc: str) -> str | None:
        files = registrations.get(svc)
        if not files or any(len(ids) != 1 for ids in files.values()):
            return None
        distinct = set().union(*files.values())
        return next(iter(distinct)) if len(distinct) == 1 else None

    unresolved: dict[str, int] = {}
    composed: dict[tuple, dict] = {}
    for edge in edges:
        svc = edge.get("target", "")
        if edge.get("relation") != "makes_callout" or not svc.startswith("externalservice_"):
            continue
        nc_id = _credential(svc)
        if nc_id is None:
            path = edge.get("source_file") or ""
            unresolved[path] = unresolved.get(path, 0) + int(edge.get("site_count", 1))
            continue
        new_edge = dict(edge)
        new_edge["target"] = new_edge["_tgt"] = nc_id
        new_edge["via_external_service"] = labels[svc]  # the registration's own spelling, not the Flow's
        new_edge.pop("_tgt_name", None)  # the registration's `uses` edge already carries the credential's name
        composed.setdefault((edge["source"], nc_id, labels[svc]), new_edge)
    edges.extend(composed.values())
    return unresolved


def _stub_missing_endpoints(nodes: list, edges: list) -> None:
    """Make callout targets that are not in the repo visible, and keep colliding host ids honest.

    * A ``makes_callout`` / ``uses`` edge to a Named Credential or external endpoint with no node (the
      credential's metadata is not in this repo) gets a stub node (``stub: true``, no source file) carrying
      the original-case name from the edge, so the edge survives the build and stays EXTRACTED. Runs before
      ``_resolve_cross_references`` for the same reason ``_ensure_stub_nodes`` does.
    * ``make_sf_id`` is lossy (``api.example.com`` and ``api-example.com`` share an id). Ids stay as they are, but
      when more than one host maps to one id the node is marked ``identity_ambiguous`` with its ``hosts`` and the
      calls to it are INFERRED (``inference_reason: host_id_collision``), because the edge cannot say which host.
    * The private ``_tgt_name`` edge key is consumed here and never reaches the graph.
    """
    hosts_by_id: dict[str, set[str]] = {}
    endpoint_nodes: dict[str, list[dict]] = {}
    for node in nodes:
        if node.get("sf_type") == "ExternalEndpoint" and node.get("label"):
            hosts_by_id.setdefault(node["id"], set()).add(node["label"])
            endpoint_nodes.setdefault(node["id"], []).append(node)
    # Apex and Flow can both emit the node for one host; keep one copy chosen by content, not arrival order.
    drop = set()
    for copies in endpoint_nodes.values():
        if len(copies) > 1:
            keep = min(
                copies, key=lambda n: (n.get("file_type") or "", n.get("source_file") or "", n.get("label") or "")
            )
            drop.update(id(n) for n in copies if n is not keep)
    if drop:
        nodes[:] = [n for n in nodes if id(n) not in drop]
        endpoint_nodes = {k: [n for n in v if id(n) not in drop] for k, v in endpoint_nodes.items()}
    ambiguous = {nid for nid, hosts in hosts_by_id.items() if len(hosts) > 1}
    for nid in ambiguous:
        for node in endpoint_nodes[nid]:
            node["hosts"] = sorted(hosts_by_id[nid])
            node["identity_ambiguous"] = True

    # Several edges may name the same target in different cases; the label must not depend on which worker
    # finished first, so use the smallest name in sorted order.
    names: dict[str, str] = {}
    for edge in edges:
        name = edge.get("_tgt_name")
        if name and (edge.get("target") not in names or name < names[edge["target"]]):
            names[edge["target"]] = name

    # A target reached only through a known *prefix* ('callout:Acme' + env) is a guess at a name, not a statement
    # that a credential called "Acme" exists, so it never gets a stub.
    prefix_only: dict[str, bool] = {}
    for edge in edges:
        if edge.get("relation") in ("makes_callout", "uses"):
            # an edge that states the name outright (a registration's ``uses``, an exact callout) is not a guess
            guess = edge.get("relation") == "makes_callout" and edge.get("inference_reason") in _PREFIX_ONLY_REASONS
            prefix_only[edge["target"]] = prefix_only.get(edge["target"], True) and guess

    known = {n["id"] for n in nodes}
    for edge in edges:
        if edge.get("relation") not in ("makes_callout", "uses"):
            continue
        target = edge.get("target", "")
        if prefix_only.get(target):
            continue
        for prefix, (sf_type, file_type) in _ENDPOINT_STUBS.items():
            if target.startswith(prefix) and target not in known:
                known.add(target)
                nodes.append(
                    {
                        "id": target,
                        "label": names.get(target) or target[len(prefix) :],
                        "sf_type": sf_type,
                        "file_type": file_type,
                        "source_file": None,
                        "source_location": None,
                        "stub": True,
                    }
                )
        if target in ambiguous and edge.get("relation") == "makes_callout":
            edge["confidence"] = "INFERRED"
            edge["inference_reason"] = "host_id_collision"
    for edge in edges:
        edge.pop("_tgt_name", None)


def _resolve_cross_references(nodes: list, edges: list) -> tuple[list, list]:
    """Mark edges to unknown targets as INFERRED instead of EXTRACTED.

    Also resolves raw_calls: callee_class.method references stored in node
    metadata during Apex extraction are turned into proper edges.
    """
    known_ids: set[str] = {n["id"] for n in nodes}
    known_lwc_ids: set[str] = {n["id"] for n in nodes if n.get("sf_type") == "LWCComponent"}
    existing_contains: set[tuple[str, str]] = {
        (e.get("source", ""), e.get("target", "")) for e in edges if e.get("relation") == "contains"
    }

    # Process raw_calls from Apex nodes and bare component refs from FlexiPage nodes
    additional_edges: list[dict] = []
    for node in nodes:
        bare_comps = node.pop("_bare_components", None)
        if bare_comps:
            from ._ids import lwc_id

            src_id = node["id"]
            source_file = node.get("source_file", "")
            for comp_name in bare_comps:
                tgt_id = lwc_id(comp_name)
                if tgt_id in known_lwc_ids and (src_id, tgt_id) not in existing_contains:
                    existing_contains.add((src_id, tgt_id))
                    additional_edges.append(
                        {
                            "source": src_id,
                            "target": tgt_id,
                            "relation": "contains",
                            "confidence": "INFERRED",
                            "source_file": source_file,
                            "source_location": None,
                            "weight": 0.7,
                            "_src": src_id,
                            "_tgt": tgt_id,
                        }
                    )

        raw_calls = node.pop("_raw_calls", None)
        if not raw_calls:
            continue
        for call in raw_calls:
            caller_id = call["caller_id"]
            callee_class = call["callee_class"]
            callee_method = call["callee_method"]
            from ._ids import apex_class_id, apex_method_id

            method_nid = apex_method_id(callee_class, callee_method)
            class_nid = apex_class_id(callee_class)
            source_file = node.get("source_file", "")
            if method_nid in known_ids:
                confidence, score = "EXTRACTED", 1.0
                target = method_nid
            elif class_nid in known_ids:
                confidence, score = "INFERRED", 0.75
                target = class_nid
            else:
                confidence, score = "INFERRED", 0.5
                target = class_nid
            additional_edges.append(
                {
                    "source": caller_id,
                    "target": target,
                    "relation": "calls",
                    "confidence": confidence,
                    "confidence_score": score,
                    "source_file": source_file,
                    "source_location": None,
                    "weight": 1.0,
                    "_src": caller_id,
                    "_tgt": target,
                }
            )

    # Build a label→id lookup for SF mention resolution from doc nodes
    label_to_ids: dict[str, list[str]] = {}
    id_to_sf_type: dict[str, str] = {}
    for n in nodes:
        id_to_sf_type[n["id"]] = n.get("sf_type", "")
        lbl = n.get("label", "")
        if lbl:
            label_to_ids.setdefault(lbl, []).append(n["id"])
        # Also index by stem without extension
        stem = lbl.rsplit(".", 1)[0] if "." in lbl else lbl
        if stem and stem != lbl:
            label_to_ids.setdefault(stem, []).append(n["id"])

    # Resolve __mention__ placeholder targets
    resolved_mention_edges: list[dict] = []
    for edge in edges:
        tgt = edge.get("target", "")
        if tgt.startswith("__mention__"):
            mention_label = edge.get("_mention_label", tgt[len("__mention__") :])
            real_targets = label_to_ids.get(mention_label, [])
            if not real_targets:
                # No match found — drop the placeholder edge (unknown SF component)
                continue
            if len(real_targets) > 1:
                # Multiple label collisions. A doc heading (Document/DocumentSection)
                # matching a doc mention is almost always noise, so prefer real SF
                # components if any exist among the matches.
                non_doc = [rid for rid in real_targets if id_to_sf_type.get(rid) not in _DOC_SF_TYPES]
                if non_doc:
                    real_targets = non_doc
            if len(real_targets) == 1:
                # Unambiguous (or disambiguated to a single non-doc candidate):
                # emit as-is, preserving the mention's own confidence score.
                new_edge = {k: v for k, v in edge.items() if k != "_mention_label"}
                new_edge["target"] = real_targets[0]
                new_edge["_tgt"] = real_targets[0]
                resolved_mention_edges.append(new_edge)
            else:
                # Still ambiguous: several equally-plausible (non-document) SF
                # components share this label. Emit an edge to each so the
                # ambiguity is visible and filterable rather than silently
                # resolved to an arbitrary first match, but discount the
                # confidence score so downstream consumers can filter it out.
                base_score = edge.get("confidence_score", 0.6)
                reduced = round(base_score * _AMBIGUOUS_MENTION_PENALTY, 2)
                for real_id in real_targets:
                    new_edge = {k: v for k, v in edge.items() if k != "_mention_label"}
                    new_edge["target"] = real_id
                    new_edge["_tgt"] = real_id
                    new_edge["confidence_score"] = reduced
                    resolved_mention_edges.append(new_edge)
        else:
            resolved_mention_edges.append(edge)
    edges = resolved_mention_edges

    # Downgrade EXTRACTED edges pointing to unknown nodes → INFERRED
    resolved_edges: list[dict] = []
    for edge in edges + additional_edges:
        tgt = edge.get("target", "")
        if tgt not in known_ids and edge.get("confidence") == "EXTRACTED":
            new_edge = dict(edge)
            new_edge["confidence"] = "INFERRED"
            if not new_edge.get("confidence_score"):
                new_edge["confidence_score"] = 0.7
            resolved_edges.append(new_edge)
        else:
            resolved_edges.append(edge)

    # F2: tag nodes whose label carries a managed-package namespace prefix (ns__Name)
    for node in nodes:
        if "namespace" not in node:
            label = node.get("label", "")
            m = _NS_PREFIX_RE.match(label)
            if m:
                node["namespace"] = m.group(1)

    return nodes, resolved_edges


def extract(
    detect_result: dict,
    *,
    parallel: bool = True,
    max_workers: int | None = None,
) -> dict:
    """Two-pass extraction from a detect() result dict.

    Pass 1: Per-file extraction (parallel if enough files).
    Pass 1b: Bundle (LWC/Aura) extraction.
    Pass 2: Cross-file reference resolution.

    Returns:
        {nodes: list, edges: list, input_tokens: int, output_tokens: int, analysis: dict}
        where ``analysis`` is the per-analyzer coverage ledger (see ``graphify_sf._ledger``).
    """
    all_nodes: list[dict] = []
    all_edges: list[dict] = []

    # Collect all single-file paths (SF metadata)
    single_files: list[Path] = []
    for file_list in detect_result.get("files", {}).values():
        single_files.extend(Path(f) for f in file_list)

    # Collect doc files (markdown, PDF, images, xlsx sidecars)
    doc_file_paths: list[Path] = []
    for file_list in detect_result.get("doc_files", {}).values():
        doc_file_paths.extend(Path(f) for f in file_list)

    # Coverage ledger bookkeeping: which files each analyzer is responsible for, and what happened to
    # them. Counts are derived from this outcome record, never from counters, so a file whose result is
    # lost (a worker exception, a pool break) cannot be mistaken for an analysed one.
    from .. import _ledger

    eligible_by_analyzer: dict[str, set] = {name: set() for name in _ledger.ANALYZERS}
    for p in single_files:
        key = _compound_suffix(p)
        for name, spec in _ledger.ANALYZERS.items():
            if key not in spec["suffixes"]:
                continue
            if name == "experience-lwr.references" and not is_lwr_content_json(p):
                continue
            if name == "experience.aura.references" and not is_aura_experience_json(p):
                continue
            eligible_by_analyzer[name].add(p)
    eligible_paths = set().union(*eligible_by_analyzer.values())
    outcomes: dict[Path, tuple[bool, int, int]] = {}

    marker_by_path: dict[Path, str | None] = {}
    for name, paths in eligible_by_analyzer.items():
        for p in paths:
            marker_by_path[p] = _ledger.ANALYZERS[name].get("marker")

    def _record(path: Path, result: dict) -> None:
        if path in eligible_paths:
            marker = marker_by_path.get(path)
            # analysed = the extractor did not flag a failure AND, when the analyzer names a scan marker,
            # reported that its scan ran (fail closed: a path that skips the scan is not "analysed")
            ok = not result.get("_failed") and (marker is None or marker in result)
            outcomes[path] = (ok, int(result.get("_sites", 0)), int(result.get("_unresolved", 0)))

    lwc_dirs = [Path(d) for d in detect_result.get("bundle_dirs", {}).get("lwc", [])]
    aura_dirs = [Path(d) for d in detect_result.get("bundle_dirs", {}).get("aura", [])]

    # Account LWC/Aura bundles in connector.references (C1/C2 channel references).
    if "connector.references" in eligible_by_analyzer:
        conn_marker = _ledger.ANALYZERS["connector.references"].get("marker")
        for bundle_dir in lwc_dirs:
            entry = bundle_dir / f"{bundle_dir.name}.js"
            eligible_by_analyzer["connector.references"].add(entry)
            eligible_paths.add(entry)
            marker_by_path[entry] = conn_marker
        for bundle_dir in aura_dirs:
            entry = bundle_dir / f"{bundle_dir.name}.cmp"
            eligible_by_analyzer["connector.references"].add(entry)
            eligible_paths.add(entry)
            marker_by_path[entry] = conn_marker

    # Phase 1: Extract single files
    use_parallel = parallel and len(single_files) > 8
    parallel_failed = False
    if use_parallel:
        # Allow overriding the multiprocessing start method (mainly for testing the
        # spawn re-exec path on Linux, where the default is fork). On macOS/Windows
        # the OS default is already "spawn"; freeze_support() in __main__ makes that
        # work for the frozen binary. Unset → use the platform default context.
        import multiprocessing as _mp

        _start = os.environ.get("GRAPHIFY_SF_MP_START")
        _ctx = _mp.get_context(_start) if _start else None
        try:
            with ProcessPoolExecutor(max_workers=max_workers, mp_context=_ctx) as executor:
                futures = {executor.submit(_extract_file, p): p for p in single_files}
                for fut in as_completed(futures):
                    try:
                        result = fut.result()
                        all_nodes.extend(result.get("nodes", []))
                        all_edges.extend(result.get("edges", []))
                        _record(futures[fut], result)
                    except BrokenProcessPool:
                        # The worker pool itself died (e.g. PyInstaller spawn
                        # bootstrap incompatibility on macOS). Partial results are
                        # unreliable — abort parallel and redo everything sequentially
                        # rather than emit a silently-truncated graph.
                        parallel_failed = True
                        break
                    except Exception as exc:
                        # A single file failed to parse — log and continue; this does
                        # not indicate a pool-level failure.
                        p = futures[fut]
                        print(f"[graphify-sf] WARNING: {p}: {exc}", file=sys.stderr)
        except (BrokenProcessPool, OSError):
            # The executor could not be created / a worker crashed at pool level.
            parallel_failed = True

        if parallel_failed:
            print(
                "[graphify-sf] WARNING: parallel worker pool failed — "
                "falling back to sequential extraction (graph will be complete, just slower)",
                file=sys.stderr,
            )
            # Discard partial parallel results to prevent duplicates, then redo
            # the full single-file extraction sequentially below.
            all_nodes.clear()
            all_edges.clear()
            outcomes.clear()
            use_parallel = False

    if not use_parallel:
        for p in single_files:
            result = _extract_file(p)
            all_nodes.extend(result.get("nodes", []))
            all_edges.extend(result.get("edges", []))
            _record(p, result)

    # Phase 1b: Bundle extraction (always sequential — they're directory-level)
    for bundle_dir in lwc_dirs:
        try:
            result = extract_lwc_bundle(bundle_dir)
            all_nodes.extend(result.get("nodes", []))
            all_edges.extend(result.get("edges", []))
            _record(bundle_dir / f"{bundle_dir.name}.js", result)
        except Exception as exc:
            print(f"[graphify-sf] WARNING: LWC bundle {bundle_dir}: {exc}", file=sys.stderr)

    for bundle_dir in aura_dirs:
        try:
            result = extract_aura_bundle(bundle_dir)
            all_nodes.extend(result.get("nodes", []))
            all_edges.extend(result.get("edges", []))
            _record(bundle_dir / f"{bundle_dir.name}.cmp", result)
        except Exception as exc:
            print(f"[graphify-sf] WARNING: Aura bundle {bundle_dir}: {exc}", file=sys.stderr)

    # Phase 1c: Extract doc files (sequential — usually few and lightweight)
    for p in doc_file_paths:
        try:
            result = extract_doc_file(p)
            all_nodes.extend(result.get("nodes", []))
            all_edges.extend(result.get("edges", []))
        except Exception as exc:
            print(f"[graphify-sf] WARNING: doc extraction failed for {p}: {exc}", file=sys.stderr)

    # Phase 2a: Create stub nodes for standard objects/flows/apex that have no
    # extracted node yet (e.g. Lead, Account with no .object-meta.xml).
    # This must run BEFORE _resolve_cross_references so that edges to standard
    # objects are not downgraded from EXTRACTED to INFERRED.
    from ..build import _ensure_stub_nodes

    # OmniStudio version merging + strict target resolution must run BEFORE
    # _ensure_stub_nodes so missing Apex/LWC/IP/DataRaptor/CustomField targets
    # never become stubs and are instead recorded in the coverage ledger.
    for path, extra in resolve_omnistudio(all_nodes, all_edges).items():
        key = Path(path)
        if key in outcomes:
            ok, sites, unresolved = outcomes[key]
            outcomes[key] = (ok, sites, unresolved + extra)

    # Experience Cloud LWR resolution runs before _ensure_stub_nodes so missing
    # views/layouts/themes/LWCs never become stubs and count in the coverage ledger.
    for path, extra in resolve_experience_lwr(all_nodes, all_edges).items():
        key = Path(path)
        if key in outcomes:
            ok, sites, unresolved = outcomes[key]
            outcomes[key] = (ok, sites, unresolved + extra)

    # Aura ExperienceBundle resolution runs before _ensure_stub_nodes so missing
    # Aura components never become stubs and count in experience.aura.references.
    for path, extra in resolve_experience_aura(all_nodes, all_edges).items():
        key = Path(path)
        if key in outcomes:
            ok, sites, unresolved = outcomes[key]
            outcomes[key] = (ok, sites, unresolved + extra)

    # Connector metadata resolution (C1-C6) runs before _stub_missing_endpoints and
    # _ensure_stub_nodes so absent channels/permissions/external credentials/objects
    # never become stubs and count in the connector.references coverage ledger.
    for path, extra in resolve_connectors(all_nodes, all_edges).items():
        key = Path(path)
        if key in outcomes:
            ok, sites, unresolved = outcomes[key]
            outcomes[key] = (ok, sites, unresolved + extra)

    # Platform event channel resolution (E1-E3) runs before _stub_missing_endpoints and
    # _ensure_stub_nodes so absent channels/objects never become stubs and count in the
    # platform-events.references coverage ledger.
    for path, extra in resolve_platform_events(all_nodes, all_edges).items():
        key = Path(path)
        if key in outcomes:
            ok, sites, unresolved = outcomes[key]
            outcomes[key] = (ok, sites, unresolved + extra)

    # Translations resolution (T1-T5) runs before _stub_missing_endpoints and
    # _ensure_stub_nodes so absent labels/tabs/apps/quickActions never become stubs
    # and count in the translations.references coverage ledger.
    for path, extra in resolve_translations(all_nodes, all_edges).items():
        key = Path(path)
        if key in outcomes:
            ok, sites, unresolved = outcomes[key]
            outcomes[key] = (ok, sites, unresolved + extra)

    # Service Cloud routing & entitlement resolution (S1-S5) runs before
    # _stub_missing_endpoints and _ensure_stub_nodes so absent objects/fields/
    # milestones/triggers never become stubs and count in service-cloud.references.
    for path, extra in resolve_service_cloud(all_nodes, all_edges).items():
        key = Path(path)
        if key in outcomes:
            ok, sites, unresolved = outcomes[key]
            outcomes[key] = (ok, sites, unresolved + extra)

    # Flow -> External Service -> Named Credential composition adds ledger-visible unresolved sites per Flow file.
    for path, extra in _compose_external_service_callouts(all_nodes, all_edges).items():
        key = Path(path)
        if key in outcomes:
            ok, sites, unresolved = outcomes[key]
            outcomes[key] = (ok, sites, unresolved + extra)
    _stub_missing_endpoints(all_nodes, all_edges)
    _ensure_stub_nodes(all_nodes, all_edges)

    # Phase 2b: Cross-file resolution
    all_nodes, all_edges = _resolve_cross_references(all_nodes, all_edges)

    return {
        "nodes": all_nodes,
        "edges": all_edges,
        "input_tokens": 0,
        "output_tokens": 0,
        "analysis": _ledger.build_analysis(eligible_by_analyzer, outcomes),
    }
