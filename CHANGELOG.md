# Changelog

All notable changes to graphify-sf are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
This project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [0.7.0] — 2026-12-31

### Added
- **Translations metadata extraction (IT-0709).** Detects and extracts `Translations` nodes from
  `translations/*.translation-meta.xml`, labelled with the language code file stem (e.g. `de`, `en_GB`).
  - Extracts deduplicated `EXTRACTED` `references` edges from `Translations` to existing `CustomLabel`
    (`<customLabels><name>`), `CustomTab` (`<customTabs><name>`), `CustomApplication` (`<customApplications><name>`),
    and `QuickAction` (`<quickActions><name>`) nodes, reusing their existing node identities without creating
    duplicate nodes or nodes for `<label>` text.
  - Unresolved names pointing to targets absent from the project produce no edge and no stub node and are counted once
    per unresolved name in the new `translations.references` coverage ledger analyzer.
  - `<customObjects>` / `<fields>`, `<reportTypes>`, and `globalValueSetTranslations` are deliberately out of scope.
- **Service Cloud routing & entitlement metadata extraction (IT-0710).** Detects and extracts six metadata types, each
  labelled with its file stem: `ServiceChannel` (`serviceChannels/*.serviceChannel-meta.xml`),
  `ServicePresenceStatus` (`servicePresenceStatuses/*.servicePresenceStatus-meta.xml`), `Skill`
  (`skills/*.skill-meta.xml`), `EntitlementProcess` (`entitlementProcesses/*.entitlementProcess-meta.xml`),
  `MilestoneType` (`milestoneTypes/*.milestoneType-meta.xml`), and `PlatformEventSubscriberConfig`
  (`platformEventSubscriberConfigs/*.platformEventSubscriberConfig-meta.xml`).
  - Extracts `EXTRACTED` edges for `ServiceChannel` `<relatedEntityType>` → existing `CustomObject` (`references`),
    `EntitlementProcess` `<SObjectType>` → existing `CustomObject` (`references`), `EntitlementProcess`
    `<milestones><milestoneName>` → `MilestoneType` matching exact file stem or `<masterLabel>` (`uses`),
    `EntitlementProcess` `<entryStartDateField>` / `<exitCriteriaFilterItems><field>` (`Object.Field`, deduplicated)
    → existing `CustomField` (`references`), and `PlatformEventSubscriberConfig` `<platformEventConsumer>` → existing
    `ApexTrigger` (`references`).
  - `Skill` and `ServicePresenceStatus` contribute nodes only; `EntitlementProcess` `<timeTriggers><actions><name>`
    workflow field-update names are deliberately left out of scope.
  - Unresolved references (such as standard objects like `Case`, standard fields like `Case.CreatedDate`, or absent
    milestones/triggers) produce no edge and no stub node and are counted in the new `service-cloud.references`
    coverage ledger analyzer.
- **`graphify-sf export erd` Mermaid ER diagram export (IT-0711).** Reads an existing `graph.json` and writes
  `<out dir>/erd.md` (default `graphify-sf-out/erd.md`) containing a deterministic Mermaid `erDiagram` block.
  - Emits every `CustomObject` node alphabetically (including standalone objects with no fields or relationships),
    with its `CustomField` children rendered as `<field_type> <name>` when `field_type` is present.
  - Emits one `<source> }o--|| <target> : "<field label>"` relationship line per `EXTRACTED` `references` or
    `master_detail` edge from a `CustomField` to a `CustomObject`, sorted deterministically by source, field, and
    target; double-quotes entity names containing spaces or characters Mermaid rejects and omits unparseable names.
- **`graphify-sf impact` and `graphify-sf diff` read-only analysis commands (IT-0706).**
  - `graphify-sf impact "<name>"` runs bounded, direction-aware BFS impact analysis (`--direction reverse|forward|both`,
    default `reverse`; `--depth N`, default `3`; `--relation R`; `--json`; `--graph <path>`) sharing the traversal
    implementation with the MCP `bfs_impact` tool. Exits 2 when the named node is not found.
  - `graphify-sf diff <base.json> <head.json>` compares two `graph.json` snapshots by `(sf_type, name)` node identity
    and `(source, target, relation)` edge identity, reporting deterministic grouped text or `--json` output, with
    `--fail-on-change` exiting 1 when anything was added or removed.
- **Aura Experience sites (`ExperienceBundle`) extraction (IT-0708).** Detects and extracts Aura-based Experience Cloud
  sites (`experiences/<Site>.site-meta.xml` with root `ExperienceBundle`, labelled with the file stem) and their route
  and view JSON items under `experiences/<Site>/routes/<name>.json` and `experiences/<Site>/views/<name>.json`
  (reusing the IT-0702 `DigitalExperienceRoute` / `DigitalExperienceView` content-item family, labelled
  `<Site>/routes/<name>` and `<Site>/views/<name>`). `themes/`, `brandingSets/`, and `config/` are ignored.
  - Extracts `EXTRACTED` edges for same-site route `routeType` → view `viewType` (`routes_to`; unmatched route types
    produce no edge and no ledger count) and view `componentName` starting `c:` → local `AuraComponent` bundle
    (`uses`, deduplicated per distinct component name; standard namespaces such as `forceCommunity:` and `siteforce:`
    are ignored).
  - Unresolved `c:` component references produce no edge and no stub node and are counted in the new
    `experience.aura.references` coverage ledger analyzer.
- **Platform event channels and Agentforce prompt templates (IT-0707).** Detects and extracts `PlatformEventChannel`
  (`platformEventChannels/*.platformEventChannel-meta.xml`, labelled with file stem), `PlatformEventChannelMember`
  (`platformEventChannelMembers/*.platformEventChannelMember-meta.xml`, labelled with file stem), and
  `GenAiPromptTemplate` (`genAiPromptTemplates/*.genAiPromptTemplate-meta.xml`, labelled with `<developerName>` or
  file stem fallback).
  - Extracts `EXTRACTED` edges for `PlatformEventChannelMember` `<eventChannel>` → `PlatformEventChannel` (`uses`,
    matching exact apiName or falling back to `<name>__chn`) and `<selectedEntity>` → existing `CustomObject` /
    `PlatformEvent` (`references`).
  - Unresolved channel or entity names (such as standard `ChangeEvents` or `AccountChangeEvent` absent from the repo)
    produce no edge and no stub node and are counted in the new `platform-events.references` coverage ledger analyzer.
  - `GenAiPromptTemplate` contributes nodes only — no edges of any kind (including `primaryModel`).
- **`graphify-sf orphans` read-only dead-metadata report (IT-0705).** Lists components that nothing points at without
  modifying `graph.json` or re-scanning the repository.
  - A node counts as in use if it has a direct inbound edge from a real (non-stub) node that is not a self-loop and
    whose relation is not `contains`, or if any descendant reachable via `contains` is in use (propagated recursively
    so Apex calls targeting `ApexMethod` nodes keep the parent `ApexClass` in use). Method sub-nodes are never listed.
  - Default scope covers `ApexClass`, `CustomField`, `Flow`, `ValidationRule`, `LWCComponent`, `AuraComponent`, and
    `PermissionSet` (excluding entry-point and container types such as `ApexTrigger` and `CustomObject`).
  - Supports `--graph <path>` (default `graphify-sf-out/graph.json`), `--json`, `--types A,B,C`, `--all`, and
    `--limit N` (caps rows per type in text mode while keeping summary counts full).
- **Connection-carrying metadata extraction (IT-0703).** Detects and extracts `LightningMessageChannel`
  (`messageChannels/*.messageChannel-meta.xml`), `CustomPermission` (`customPermissions/*.customPermission-meta.xml`),
  `ExternalCredential` (`externalCredentials/*.externalCredential-meta.xml`), and `EmailTemplate`
  (`email/**/<Name>.email-meta.xml` at any folder depth including `unfiled$public/`; `.email` content files are not
  nodes), labelled with their apiName (file stem).
  - Extracts `EXTRACTED` edges for LWC `@salesforce/messageChannel/<Channel>__c` (and exact apiName) →
    `LightningMessageChannel` (`uses`), Aura `<lightning:messageChannel type="<Channel>__c"/>` →
    `LightningMessageChannel` (`uses`), `PermissionSet` / `Profile` `<customPermissions>` → `CustomPermission`
    (`references`), `CustomPermission` `<requiredPermission>` → `CustomPermission` (`references`),
    `NamedCredential` `<externalCredential>` → `ExternalCredential` (`uses`), and `EmailTemplate`
    `<relatedEntityType>` → existing `CustomObject` (`references`).
  - References naming absent targets produce no edge and no stub node and are counted in the new
    `connector.references` coverage ledger analyzer; `PermissionSet.externalCredentialPrincipalAccesses` is
    deliberately not linked.
- **Experience Cloud LWR (Digital Experience) extraction (IT-0702).** Detects and extracts modern Enhanced LWR sites:
  `DigitalExperienceBundle` (`digitalExperiences/site/<Workspace>/<Workspace>.digitalExperience-meta.xml`),
  `DigitalExperienceConfig` (`digitalExperienceConfigs/*.digitalExperienceConfig-meta.xml`), and one node per
  `sfdc_cms__*/<apiName>/` content item (`DigitalExperienceAppPage`, `DigitalExperienceBrandingSet`,
  `DigitalExperienceLanguageSettings`, `DigitalExperienceMobilePublisherConfig`, `DigitalExperienceRoute`,
  `DigitalExperienceSite`, `DigitalExperienceStyles`, `DigitalExperienceTheme`, `DigitalExperienceThemeLayout`,
  `DigitalExperienceView`), labelled with its `apiName`.
  - Extracts `EXTRACTED` edges for route → same-workspace view (`routes_to`), view → themeLayout composed through the
    workspace theme's `layouts[]` or direct `apiName` match (`uses`), theme → themeLayout (`uses`), appPage → theme
    (`uses`), and component tree `"type": "component"` `"definition": "c:<name>"` → local `LWCComponent` (`uses`),
    walking nested regions/components to any depth.
  - Non-`c:` namespaces (e.g. `community_layout:*`, managed packages), `"type": "region"` nodes, and `attributes`
    strings produce no local LWC edges; unresolved LWR references produce no edges or stubs and are recorded in the
    `experience-lwr.references` coverage ledger analyzer.
- **OmniStudio metadata extraction (IT-0701).** Detects and extracts the four modern Metadata API OmniStudio types
  (accepting both singular and plural directory spellings): `OmniScript` (`omniScripts/*.os-meta.xml`),
  `OmniIntegrationProcedure` (`omniIntegrationProcedures/*.oip-meta.xml`), `OmniUiCard`
  (`omniUiCard/*.ouc-meta.xml`), and `OmniDataTransform` (`omniDataTransforms/*.rpt-meta.xml`).
  - Versioned files sharing the same root `<name>` merge deterministically into a single node per logical component.
  - Extracts `EXTRACTED` edges for OmniScript → `OmniIntegrationProcedure` (`invokes`), OmniScript → local
    `LWCComponent` (`uses`), OmniScript → `OmniDataTransform` (`invokes`), OmniScript / `OmniIntegrationProcedure` →
    `ApexClass` (`calls`), `OmniUiCard` → `OmniIntegrationProcedure` (`invokes`), and `OmniDataTransform` → SObject /
    `CustomField` (`references`; standard fields and `sampleDataSourceResponse` blobs produce no edges or field nodes).
  - Unresolved OmniStudio mentions produce zero edges (no guessed stubs) and are recorded in the `omnistudio.references`
    coverage ledger analyzer.

---

## [0.6.2] — 2026-12-31

Dependency security refresh and four Apex/FlexiPage extraction fixes.

### Fixed
- **Apex `Database.*` DML is now detected (#59).** `Database.insert`, `update`, `upsert`, `delete`, `merge`, and
  `undelete` (including `AccessLevel.USER_MODE` overloads) resolve their first argument through `_extract_var_types`
  and emit the same `dml` edge (`INFERRED`, with `operation`) as statement-form DML; unresolvable literals and method
  calls produce no edge.
- **Apex Custom Metadata `getAll()` is now detected (#59).** `X__mdt.getAll()` emits the same `reads_config`
  (`INFERRED`) edge as `X__mdt.getInstance(...)`.
- **Apex custom field references are now extracted (#59).** Explicit `ObjectName.Field__c` references (`EXTRACTED`,
  downgraded to `INFERRED` if the field metadata is absent) and `var.Field__c` accesses whose receiver resolves via
  `_extract_var_types` (`INFERRED`) emit `references` edges to the `CustomField` node (`field_id`). Standard fields
  and unresolved or chained traversals produce no edges or field nodes.
- **Unprefixed FlexiPage components now link to local LWCs (#59).** Bare `componentName` values without a non-local
  namespace prefix (`flexipage:`, `force:`, `lightning:`, `aura:`, `community:`, `runtime_*`, `*__*`) emit a
  `contains` (`INFERRED`) edge to `lwc/<name>` only when that bundle exists in the scanned project; bare names with no
  matching local bundle produce no edge.

### Security
- **Refreshed `uv.lock` clears 43 advisories across 4 packages** (`filelock` via `pip-audit` → `CacheControl`,
  `pypdf` in the `docs` extra, `opentelemetry-api` via `anthropic`, and `pillow` via `matplotlib`). One unfixed
  `pillow` advisory remains (`CVE-2026-137940` / `GHSA-rr9w-vmjp-9cg9`), with no upstream release yet; `pillow` is
  only pulled in transitively by `matplotlib` in the `svg` extra and is not used by graphify-sf itself.

### Changed
- **Raised `pypdf` floor from `>=6.19` to `>=7.2.0`** in `[docs]`/`[all]` for `CVE-2026-150312` (`pypdf` 6.21.x is
  vulnerable). The refreshed lock also updates major/minor locked versions including `anthropic` 2.x, `openai` 3.77,
  `watchdog` 7, `pypdf` 7.4, and `numpy` 2.6.

---

## [0.6.1] — 2026-10-30

Corrects how Flow HTTP callouts are read. 0.6.0 resolved `actionType=httpCallout`, but Flow Builder's HTTP Callout is
stored as `actionType=externalService` (`actionName` is `Service.operation`; the Metadata API `InvocableActionType`
list has `externalService` and no `httpCallout`). In a real org nearly every Flow callout therefore counted as an
unresolved site and produced no edge.

### Fixed
- **Flow `externalService` actions now produce edges.** The Flow gets a `makes_callout` edge (EXTRACTED, `site_count`
  per action, `source_location` = action name) to an `ExternalService` node named by the part of `actionName` before
  the first dot. If that service's registration is in the repo and names exactly one Named Credential, a second,
  composed `makes_callout` edge (EXTRACTED) goes from the Flow to the credential with `via_external_service` naming the
  service; the two hops stay visible. If the registration is missing, names no credential or several, or two files for
  the same service disagree (a legacy and a current suffix, two package directories), the sites count as `unresolved`
  in `callout-edges.flow-http` and no credential is guessed. Registrations name the credential in
  `<namedCredentialReference>` (current) or `<namedCredential>` (older); both are read. `actionName` must be exactly
  `Service.operation`. A service whose registration is not in
  the repo becomes a stub node, like a missing Named Credential. An action name without a usable service part is an
  unresolved site.
- **External Service registrations are now read.** Real SFDX source is
  `externalServiceRegistrations/<Name>.externalServiceRegistration-meta.xml`; only the unused
  `.externalService-meta.xml` was recognised, so real registrations (and their `uses` edge to the Named Credential)
  were ignored. Both suffixes are accepted now, and the node carries `named_credential_type` when the registration
  states it. Graphs gain `ExternalService` nodes and `uses` edges on projects that have registrations, which can
  shift community ids.
- The 0.6.0 wording that Flow callouts are read from `httpCallout` actions only was wrong. `httpCallout` (the
  hand-written shape with `callout:{{Name}}` in the action name or a `url` input) is still read.

---

## [0.6.0] — 2026-10-29

Integration endpoints: `makes_callout` edges now say which Named Credential or external host an Apex class, trigger
or Flow calls and how sure the tool is, targets missing from the repo become stub nodes, and `graph.json` records
which analyses ran (the coverage ledger). Three bugs found along the way are fixed here too.

**Upgrade notes.** Graphs built by 0.6.0 differ from 0.5.0 ones in a few visible ways: literal `https://` callouts are
EXTRACTED instead of INFERRED; new stub nodes (`NamedCredential`, `ExternalEndpoint`) appear, which can shift community
ids and counts; Apex files with unparseable headers now have nodes; Apex triggers are scanned for callouts; and
`graph.json` has a top-level `graphify_sf` block. A consumer that wants to draw conclusions from the absence of a
callout should gate on `graphify_sf.capabilities` containing both `callout-edges.apex` and `callout-edges.flow-http`,
treat INFERRED edges as candidates, and ignore `test_context: true` edges when it only cares about production code.
Graphs without the block were not analysed; rebuild them.

### Fixed
- **`deduplicate_by_label` no longer drops nodes whose label has no ASCII letters or digits** (for example Japanese Flow element labels) when any other pair of nodes was merged.
- **A commented-out or quoted `setEndpoint(...)` no longer creates an EXTRACTED callout edge.** The Apex callout
  scan read the raw source, so `// req.setEndpoint('callout:Old_NC');`, a block comment, or the same text inside
  a string literal produced a `makes_callout` edge to `Old_NC`. The call must now be real code.
- **`export graphml` works on real graphs.** It raised `TypeError: GraphML does not support type NoneType` because
  every node has `source_location: None`. The export now drops `None` attributes, writes lists and dicts as JSON
  text, and leaves out graph-level metadata.
- **The git merge driver no longer lets the base win or resurrects deleted nodes.** It unioned the base, ours and
  theirs, so a node deleted on one branch came back and the base's attributes won. It now does a real 3-way merge:
  kept when both branches have a node or edge or when one branch added it, deleted when the base had it and either
  branch dropped it (modified-vs-deleted resolves to deleted; `graph.json` is regenerated by the next build), and
  attributes merge per attribute with ours winning conflicts and the base never winning. Edges are matched on their
  logical identity — every field except the volatile ones (`key`, `source_file`, line-number `source_location`, the
  derived `confidence_score`, the constant `weight`, `site_count`) — so a moved line or a recomputed score does not
  make an edge look new and a one-sided deletion sticks; `dml` create and update stay separate edges, and an
  attribute a newer version adds can only split edges, never merge distinct ones. Edges whose endpoint was deleted are
  dropped, so a deleted class does not come back as a stub.
- **A malformed `graph.json` can no longer be merged as an empty graph.** `merge-graphs` aborts before writing
  anything if any named input is unreadable or lacks the `nodes`/`links` arrays, and the merge driver exits
  non-zero (leaving `ours` untouched, so git reports a conflict) if `ours`, `theirs` or a non-empty base is
  malformed. A missing or zero-byte base means "no common ancestor" and gives a plain union.

### Added
- **A coverage ledger in `graph.json`.** A full run now writes a top-level `graphify_sf` block:
  `{"version", "analysis": {<analyzer>: {"status", "eligible", "analyzed", "failed", "sites", "unresolved"}}, "capabilities": [...]}`.
  `capabilities` is derived: the analyzers whose status is `complete`. A graph without the block was never
  analysed, so a consumer can tell "no edges because there is nothing there" from "no edges because nobody
  looked". Counts come from a per-file outcome record, so a file whose extractor raised or whose worker was
  lost counts as failed (`analyzed + failed == eligible` always holds); `complete` means no file failed, `partial`
  some, `failed` all, and zero eligible files is `complete`. Only a full pipeline run (including `--update`, hooks and
  watch rebuilds) writes counters. `cluster-only` and `export json` carry the block through untouched and never
  create or upgrade one; `merge-graphs` and the merge driver write a status-only meet (`"scope": "merged"`, worst
  status per analyzer, an input without a block counts as `not_run`, no counters). `graphify-sf stats` and the
  MCP `graph_stats` tool show it (the MCP fields are `null` when a graph has no block). "Complete" is relative to what
  graphify-sf scanned: files skipped by `.gitignore` / `.forceignore` and bundle or document extraction are not part of an
  analyzer. Only the top-level block counts; a nested `graph.graphify_sf` is ignored and never promoted. Both callout analyzers (`callout-edges.apex`, `callout-edges.flow-http`) are live, so a clean build advertises both
  capabilities.

- **Apex callout endpoints are resolved statically, with a stated confidence.** `setEndpoint(...)` is evaluated as a
  `+` concatenation of string literals and the file's own `String` constants (`static final`, `final`, or instance).
  The edge is EXTRACTED when the target is proven: the whole expression is constant (`'callout:Acme' + '_ERP'` →
  `Acme_ERP`; `BASE + '/v1'` with `BASE = 'callout:Acme_NC'`), or the known prefix already has a delimiter after the
  credential or host (`'callout:Acme/v1/' + id`). A literal `https://host/...` is now EXTRACTED (it was INFERRED).
  `'callout:Acme' + env` is INFERRED with `inference_reason: "dynamic_suffix"` (`"non_final_static"` when the dynamic
  part is a non-final field), because the suffix could extend the credential name; a partial host such as
  `'https://api' + sub` yields no edge. The receiver is classified: a proven `HttpRequest` keeps those rules, a
  receiver declared as another type is not a callout and is ignored, and an unknown receiver is INFERRED
  (`receiver_unproven`). Sites are grouped per `(target, confidence, test_context, inference_reason)` into one edge
  with `site_count` and the first `source_location`, so production and test calls, or EXTRACTED and INFERRED calls to
  one target, stay separate parallel edges. Sites in `@IsTest` classes or methods and in `testMethod` methods carry
  `test_context: true`. Apex triggers are scanned too. The `callout-edges.apex` ledger entry counts `sites` and
  `unresolved` (sites that did not reach a credential or host); a file whose extractor does not report its sites counts
  as failed. When `unresolved > 0`, treat "no callers" findings as candidates. Counts are taken per site by the
  extractor, before cross-file adjustments (a host-id collision later downgrades its edges to INFERRED without
  changing `unresolved`). A name resolves to a constant only if the file declares it exactly once in any form
  (field, property, local, parameter, for-each variable, later declarator); a shadowed or redeclared name is dynamic.
  An argument with a ternary, comparison or assignment (`?`, `:`, `=`, `!`, `<`, `>`, `&`, `|`) is dynamic as a whole.
  `this.a.b.setEndpoint(...)` and `obj.field.setEndpoint(...)` have an unknown receiver; `new Other().setEndpoint(...)`
  is not a callout. A target known only by a prefix (`'callout:Acme' + env`) keeps its INFERRED edge but never gets a
  stub node, because the real credential is probably `Acme_Something`.
- **Flow HTTP callouts are read from `httpCallout` actions, with the target taken from the place that names it.**
  The Named Credential is `<actionName>callout:{{Name}}</actionName>` (the shape Flow Builder writes); when the action
  has no such name, the `url` / `endpoint` input is used (`callout:Name/path`, or a literal `https://host/...`, which
  creates its `ExternalEndpoint` node). Other string inputs are query, header or body values and are ignored, and an
  action that names more than one target is not resolved. Resolved targets are EXTRACTED, with `source_location` set
  to the action name and `site_count` counting actions. A `callout:` string in any other action type (an email body,
  an Apex invocable action's input) no longer produces an edge. Names must be exactly `[A-Za-z0-9_]+` followed by
  `/`, `?`, `#` or the end; hosts with merge fields, escapes, spaces, backslashes or non-ASCII characters are not
  trusted (a trailing dot is dropped). The Apex resolver applies the same name and host rules. Every `httpCallout` action
  is a site in the `callout-edges.flow-http` ledger entry, and so is every `externalService` action, which is counted
  but not resolved in this version; sites that yield no edge count as `unresolved`, so a Flow-only consumer can tell
  "no callers" from "callers we could not read". Hosts that share an id (`api.example.com`, `api-example.com`) each
  get their node, so the collision is flagged even inside one file.
- **Callout targets that are not in the repo now appear in the graph.** A `makes_callout` (Apex, Flow) or `uses`
  (External Service, External Data Source) edge to a Named Credential whose metadata is not in the project used to be
  dropped when the graph was built, so a class calling `callout:Not_In_Repo` showed no callout at all. The target is
  now a stub node (`stub: true`, no `source_file`, exact `sf_type`, original-case label) and the edge stays
  EXTRACTED. A real node always replaces a stub with the same id, in either order (in a 3-way merge only when both sides added it; a deleted metadata file stays deleted). A stub is never folded into a different node that merely has a similar label.
- **A Flow that calls a literal URL now creates the `ExternalEndpoint` node itself.** Before, the edge survived only
  if some Apex class happened to call the same host; otherwise it was dropped.
- **`ExternalEndpoint` ids that collide are flagged instead of silently conflated.** `make_sf_id` is lossy, so
  `api.example.com` and `api-example.com` share an id. Ids are unchanged, but such a node now carries
  `identity_ambiguous: true` and `hosts: [...]`, and calls to it are INFERRED with
  `inference_reason: "host_id_collision"`; do not read "unreferenced" off an ambiguous node. Adding a second host
  that collides with an existing one can therefore turn an earlier EXTRACTED edge INFERRED.
- **Apex files whose class header the declaration regex misses are no longer invisible.** A `.cls` file whose own
  declaration the header regex cannot parse (typically a dotted `implements Database.Batchable<sObject>`, or a
  header without an access modifier) produced no node and no analysis, and an inner type with an access modifier
  could rename the outer class. The header named after the file is now preferred; when it cannot be parsed, the file
  gets a node named after it (`declaration_unparsed: true`, kind taken from the `class`/`interface`/`enum` keyword)
  and is analysed like any other class. A `.cls` file that declares no Apex type (LaTeX, VB6) still produces
  nothing. Many more real ApexClass nodes can appear (every Batchable); no existing id changes, and ApexClass inbound
  EXTRACTED counts are identical to 0.5.0 on every test fixture. Classes started only through
  `Database.executeBatch(new X())` have no inbound edge, so an orphan list will list them.

### Changed
- A Named Credential name in a callout ends at `/`, `?` or `#`; a merge-field host such as `https://{!Host}/x` is not an endpoint.
- `merge-graphs` now fails on a malformed input where it used to skip it silently.
- The merge driver takes no output-directory lock: git hands it its own temporary `.merge_file_*` files, never the
  live `graph.json`, so there is nothing to serialise against.

---

## [0.5.0] — 2026-10-28

Housekeeping release: Python 3.10 is dropped, OpenAI's default model changes, and the release pipeline
stops trusting moving inputs. There are no changes to extraction or to the graph.

### Removed
- **Python 3.10.** It reached end of life this month. `graphify-sf` now requires Python 3.11 or newer;
  on 3.10, `pip` keeps resolving **0.4.7** (the last release that supports it). CI tests 3.11–3.14. The
  npm package and the prebuilt binaries are unaffected (the binaries bundle Python 3.12).

### Changed
- **OpenAI default model: `gpt-4.1-mini` → `gpt-6-luna`.** OpenAI shuts `gpt-4.1-mini` down on 2027-01-14
  and names `gpt-6-luna` as its replacement. Price $0.40/$1.60 → $0.10/$0.50 per 1M tokens, but
  `gpt-6-luna` is a reasoning model, so its reasoning tokens are billed as output and the real cost
  depends on the token mix.
  - For `gpt-6*` models the request omits `temperature` and sets `reasoning_effort="low"`. Other models
    (for example `GRAPHIFY_SF_OPENAI_MODEL=gpt-4.1-mini`, which keeps working until its shutdown) are sent
    exactly what they were before.
  - If the API rejects `temperature` or `reasoning_effort` with a 400, the request is retried once
    without them and the rejection is remembered for the rest of the run. This applies to the `openai`
    backend only; the Gemini, Kimi and Ollama backends are unchanged.
  - If a reasoning model spends the whole output budget thinking and returns nothing, the message now
    says so and points at `GRAPHIFY_SF_MAX_OUTPUT_TOKENS`; the chunk is still bisected as before.
  - Cost lines say "at default-model rates" when `GRAPHIFY_SF_OPENAI_MODEL` selects another model.
  - **Not verified against the live API** (no OpenAI key was available): the `temperature` and
    `reasoning_effort` handling and the price come from OpenAI's documentation. If you see a 400 or an
    odd bill, set `GRAPHIFY_SF_OPENAI_MODEL=gpt-4.1-mini` and tell us.

### Security / release pipeline
- **Every GitHub Action is pinned to a commit SHA** (including `pypa/gh-action-pypi-publish`, which was a
  moving branch); uv and npm are pinned to exact versions, and the release jobs do not use caches.
- **The Linux binary's base images are pinned by digest** (`.github/docker/manylinux-*/Dockerfile`, kept
  current by Dependabot). The `dnf upgrade` inside the container is deliberately not pinned: it brings
  the bundled libraries to the latest security errata. The two `dnf` calls now retry on mirror errors.
- **Binary-build dependencies are hash-locked.** PyInstaller, pyelftools and setuptools live in a
  `binary` dependency group in `uv.lock`; every binary build installs a hash-checked export of it
  (`pip --require-hashes --only-binary=:all:`) and then the project with `--no-build-isolation`. The
  documentation extras are no longer installed for the binary (they were excluded from it anyway).
- **Build legs can no longer write to the release.** `release-binaries.yml` is split into `resolve` →
  `build-binaries` (read-only; third-party build code) → `attach-assets` (the only job that writes the
  release; runs no PyPI or npm package code) → `publish-npm` (npm OIDC token, no release write access).
  Published assets are still never replaced, the checksums are computed from the published bytes, and
  the npm job verifies the binaries it packs against them.
- **`publish.yml`:** the PyPI OIDC permission is now only on the publish job, not the build job.
- **Both release workflows refuse a tag that differs from `pyproject.toml`'s version**, so PyPI and npm
  can't be published at different versions; a test also keeps `pyproject.toml`, `uv.lock` and the npm
  package and its five platform pins in step.
- **`workflow_dispatch` has a `dry_run` mode** that builds from the dispatching ref and exercises every
  job without writing to the release or the npm registry (it packs instead of publishing, outside the
  `npm` environment).
- **A manual re-run needs a tag from v0.5.0 on.** Older tags predate the hash-locked build and fail an
  explicit preflight check.
- PR CI now also builds the macOS Intel binary and checks that `uv.lock` is up to date.

### Known issues
- `publish.yml` (PyPI) and `release-binaries.yml` (binaries, npm) both start on `release: published` and
  are independent, so PyPI can ship while the binary build fails. Re-running the failed jobs finishes the
  release. Gating PyPI on the binaries is planned.
- The smoke-test distro images and the runner images (`ubuntu-latest`, `windows-latest`) are still
  referenced by tag.

---

## [0.4.7] — 2026-10-23

A small release for the git hooks and `graph.json` writes. Two behaviours change; see **Changed**.

### Fixed
- **`graphify-sf hook install` never updated an installed hook.** It stopped at "already installed", so
  none of the hook fixes since 0.4.4 (the 0.4.5 file filter, the 0.4.6 append-only log, and the
  rotation below) reached existing repositories unless you ran `hook uninstall` first. It now replaces
  graphify-sf's own block with the current one and leaves the rest of the hook file alone (including
  `core.hooksPath` and Husky hooks; a symlinked hook is written through the link and keeps its
  mode); anything you edited inside graphify-sf's own block is replaced. It says `updated`, `already up to date`, or, if the block has
  lost its end marker, leaves the file untouched and tells you to remove the section by hand
  (`hook uninstall` now says the same instead of claiming it removed it). **Run `graphify-sf hook install`
  again in each repository after upgrading.**
- **The hook log grew without limit.** `~/.cache/graphify-sf-rebuild.log` is now moved to
  `graphify-sf-rebuild.log.1` once it passes 1 MiB (about 1–2 MiB is kept). The check only reads file
  metadata and can't fail the hook, so it is safe under `set -e`. Two hooks racing can lose one
  rotation's log lines.
- **A killed run left `.graph.json.<pid>.<id>.tmp` files behind.** The next write removes ones that
  are an hour old and match that exact name; other files, symlinks and directories are never touched.
- **A bind-mounted `graph.json` gave a bare error.** (Docker `-v host/graph.json:/out/graph.json`
  can't be replaced by a rename; it failed since 0.4.6.) The error now says why and how to proceed.

### Changed
- **`GRAPHIFY_SF_NONATOMIC_WRITE=1` allows an in-place write for exactly that case** (`EBUSY` or
  `EXDEV`). It is off by default because it is not crash-safe: an interrupted write can leave a
  damaged `graph.json`. The old content is restored if the write fails, and the complete new graph is
  kept beside it as a `.tmp` file (the next write removes it once it is an hour old). Mounting the output directory instead needs no switch. A `graph.json` that can't be
  replaced because it is held open or the directory is read-only (`PermissionError`) still fails and
  leaves the old file untouched.
- `hook install` rewrites graphify-sf's block in hook files that already contain it (see Fixed).

---

## [0.4.6] — 2026-10-23

A bug-fix release for the output directory, concurrent runs and `graph.json` writes. Four
behaviours change; each is listed under **Changed**.

### Fixed
- **A custom `--out` inside the project was scanned as part of the project.** Only the name
  `graphify-sf-out` was skipped, so with `--out <project>/reports` (or `GRAPHIFY_SF_OUT`) the run's
  own `GRAPH_REPORT.md` and `graph.html` were read back in as documents, and the graph grew on every
  run (6 → 24 → 26 links on a small project). The output directory is now never scanned, whatever it
  is called and however its path is spelled (case, `out/.`). A run that skips one prints
  `not scanning the output directory …`. If `--out` is the project root itself it can't be excluded,
  and a warning says so.
- **Git hooks, the CLI and `watch` could overwrite each other's output.** The post-commit and
  post-checkout hooks both start a background rebuild, and nothing stopped two runs from writing the
  same files with the older tree finishing last. Runs now take turns per output directory: a plain
  or `--update` run, the git hooks, `watch`, `cluster-only`, `export json` and `merge-graphs`. The
  second prints `another run is updating <dir>; waiting…` and continues when the first is done. The
  other `export` formats don't take the lock.
  - It gives up with exit 1 after 15 minutes. Set `GRAPHIFY_SF_LOCK_TIMEOUT` (seconds) to change
    that. Each hook run waits its own turn, so several quick commits mean several rebuilds in a row.
  - `watch` waits as long as it takes, and folds the changes that arrive meanwhile into one rebuild
    instead of queueing one per change. Its first build is skipped if a run that held the lock
    already produced `graph.json`.
  - A run that is killed does not leave the lock behind, and neither do its extraction workers.
  - **Not covered:** Windows (no `flock`) and filesystems that don't support it (some network
    mounts) run unlocked, as before. A warning says so when the filesystem refuses the lock.
- **An interrupted run could leave a truncated `graph.json`.** It is now written to a temporary file
  and renamed into place, so `serve` and other readers see the old file or the new one. If the
  rename keeps failing (on Windows, another program holding the file open), the run exits 1 with a
  clear error and the previous `graph.json` is left untouched. Permission bits and symlinks are
  kept; hardlinks, owner and ACLs are not. A run killed at the wrong moment can leave a hidden
  `.graph.json.*.tmp` file in the output directory.
- **A refused write still produced a report and HTML.** When `graph.json` was not written, the new
  `GRAPH_REPORT.md`, `graph.html`, labels and `manifest.json` were still written next to the old
  graph, and `check-update` then hid the stale graph. `graph.json` is now written first, and the
  report, labels, manifest and HTML are written only after it succeeds. `cluster-only` and
  `merge-graphs` write the graph first too, and `cluster-only`, `merge-graphs` and `export json`
  exit 1 with one error line when the graph can't be written. (Converted `.docx`/`.xlsx` sidecars
  are produced while scanning, so they can exist even when the graph isn't written.)
- **The npm launcher printed a doubled prefix** (`graphify-sf: graphify-sf: sha256 mismatch …`).
- **CHANGELOG link references** stopped at 0.3.5; 0.3.6–0.4.6 are added.

### Changed
- **A plain run that would shrink `graph.json` now exits 1** (it printed a warning and exited 0).
  The old graph is kept and nothing else is written. `--force` still overrides, and `--update`
  never needs it.
- **Document sidecars** (converted `.docx`/`.xlsx`) are written under `<out>/converted` instead of
  always `<project>/graphify-sf-out/converted`. They only move when the output directory isn't
  `<project>/graphify-sf-out`: a custom `--out`, or running from a different directory (the
  default `graphify-sf-out` is relative to where you run the command). A stray
  `graphify-sf-out` folder no longer appears in the project, except when `--out` is the project root.
- **A read-only `graph.json` is replaced** on macOS and Linux (the old in-place write failed on it; on Windows it still fails), while a `graph.json`
  that is a single-file bind mount, or sits in a directory you can't write to, now fails (exit 1).
- **The hook log is appended to** instead of overwritten, so two hooks can't scramble it; it is not
  trimmed. Run `graphify-sf hook uninstall` and `graphify-sf hook install` to get the new hook text.
  The lock needs no reinstall: it lives in the CLI that the hooks call.

---

## [0.4.5] — 2026-10-23

A bug-fix release. One fix changes behaviour: `--update` now rebuilds the graph instead of merging
into it.

### Fixed
- **`--update` duplicated edges and kept deleted files.** Extraction was never incremental: `--update`
  re-parsed every file and then unioned the result with the previous `graph.json`. Every run added
  another copy of each edge (6 → 12 → 18 links on a small project), and nodes and edges from deleted
  files were never removed. `--update` now builds the graph from this run's extraction alone, so
  repeated runs produce the same graph and deleted files drop out.
  - `--update` may shrink `graph.json` without `--force`, because a smaller graph is the correct
    result after files are deleted or edited. It covers exactly the path it is given, so `--update`
    on a subdirectory replaces the graph with that subdirectory. A file that fails to parse drops out
    until it parses again.
  - `--update` refuses, exits 1 and writes no graph when the old graph holds LLM-derived facts and
    this run merged none (no `--backend`, or the backend was missing or failed completely). The
    hooks and the watcher never pass `--backend`, so without this check they would silently discard
    paid LLM output. `--force` drops the LLM facts anyway. If the backend fails only partly, the LLM
    facts are replaced by what succeeded.
    - LLM output is now tagged `extractor: "llm"`. Graphs from older versions are recognised by the
      relative `source_file` that LLM nodes and edges carry; static extractors record absolute paths.
  - The `watch` command and the hooks installed by `graphify-sf hook install` run `--update`, so they
    follow these rules too. A graph built with `--update` on 0.4.4 or earlier may contain duplicate
    edges; one run on 0.4.5 replaces them. A graph built with `--include-ignored` loses the ignored
    files on the next `--update` that doesn't pass it.
- **`built_at_commit` recorded the wrong repository.** It came from `git rev-parse HEAD` in the
  process's working directory, so running graphify-sf from another checkout (as sf-cockpit does)
  stamped that checkout's commit. It now comes from the analysed project's repository, read before the
  scan starts, and inherited `GIT_DIR`/`GIT_WORK_TREE` variables no longer redirect it. It is omitted
  when the project isn't in a git repository.
  - `cluster-only` and `export json` keep the commit the graph was built from instead of stamping the
    current one.
  - `merge-graphs` and the git merge driver record none, because a merged graph has no single
    source commit.
- **The tree and call-flow HTML exports rendered node text as markup.** Node labels and source paths
  come from project files. `export tree` wrote them into its tooltip with `innerHTML` and embedded the
  data without escaping `</`, so a crafted file name or markdown heading could inject HTML or script
  into the page. The tooltip is now built from text nodes, and every `<` in the embedded data (in
  `graph.html` too) is escaped, so node text can't close the `<script>` element or blank the page with
  `<!--`. `export callflow` now HTML-escapes the Mermaid source and keeps quotes inside labels.
- **The `export tree` page never rendered.** Its script had a syntax error
  (`d3.linkHorizontal(){x: …}`), so the browser rejected the whole script and the page stayed blank.
- **The watcher and the post-commit hook ignored most metadata.** `watch` only reacted to 17 file
  suffixes, so changes to LWC and Aura components, Named Credentials, External Services, Remote Site
  Settings, sharing rules, reports and many other types never triggered a rebuild. It now reacts to:
  - every suffix the detector classifies;
  - files in LWC and Aura bundles;
  - renames away from those;
  - deleted or moved folders.

  It skips the same directories as the detector, plus `.sf`, counted from the watched folder down, so
  a project inside a `build/` or `.claude/worktrees/` folder is still watched. It ignores open/close
  events, which could retrigger rebuilds on some platforms. Reference documents (`.md`, `.pdf`, …)
  still don't trigger a rebuild.

  The post-commit hook likewise skipped commits that changed only LWC, Aura or Visualforce files. To
  get the new hook, run `graphify-sf hook uninstall` and then `graphify-sf hook install`.

### Changed
- `export.to_json()` stamps `built_at_commit` only when it is passed one, and
  `export._git_head()` now takes the project path. Both previously used the process's working
  directory.

### Removed
- `graphify_sf/cache.py`, an extraction cache that nothing called, and `build.build_merge_sf`, which
  only `--update` used and which duplicated edges.

---

## [0.4.4] — 2026-10-21

A Linux-compatibility release for the npm binaries. The Python package is unchanged apart from its
version.

### Fixed
- **The Linux binaries now run on glibc 2.28 and newer.** Every Linux binary to date (0.3.2–0.4.3,
  x64 and arm64) needed glibc 2.38, so it failed with `GLIBC_2.38 not found` on Debian 12 (bookworm,
  including `node:*-bookworm` Docker images), Ubuntu 22.04, and RHEL/AlmaLinux 9. Reported by the
  sf-cockpit maintainers (sf-cockpit #38).
  - The cause: the launcher only needs GLIBC_2.14/2.17, but PyInstaller bundles `libpython`,
    `libcrypto`, `libreadline` and Python's extension modules from the build machine. That machine was
    the Ubuntu 24.04 runner (glibc 2.39).
  - The Linux binaries are now built inside `manylinux_2_28` (AlmaLinux 8, glibc 2.28), using
    AlmaLinux's security-maintained Python 3.12.
  - Supported: RHEL/AlmaLinux/Rocky 8+, Debian 11+, Ubuntu 20.04+, Amazon Linux 2023. Older glibc
    (Amazon Linux 2, CentOS/RHEL 7) and musl-based distros (Alpine) aren't supported by the binary;
    `pipx install graphify-sf` works there.
  - The binary's bundled runtime libraries now come from EL8 and are maintained by Red Hat: Python
    3.12.15, OpenSSL 1.1.1k (with backported fixes) and expat 2.5.0. The build applies all EL8
    errata first and logs the bundled package versions. The binary does no TLS: the LLM SDKs aren't
    bundled, and OpenSSL is used only for hashing.
  - A smoke run with `OPENSSL_FORCE_FIPS_MODE=1` (as on FIPS-mode hosts) builds a graph
    successfully. This shows the binary works there; it isn't a FIPS-compliance claim.

### CI and maintenance
- **A glibc gate.** It extracts every library bundled into the Linux binary and fails the build if
  any needs a glibc newer than 2.28.
- **Smoke tests.** The built binary runs `--version` and builds a real graph on every supported
  family, natively on x64 and arm64: AlmaLinux 8 (glibc 2.28), Debian 11 (2.31), Ubuntu 20.04 (2.31),
  AlmaLinux 9 (2.34), Amazon Linux 2023 (2.34), Ubuntu 22.04 (2.35) and Debian 12 (2.36). There is
  also a forced-FIPS run. These run in the release workflow and in a new `linux-binary` CI job on
  every PR.
- **One shared PyInstaller build script** (`.github/scripts/pyinstaller-build.sh`) now serves every
  platform, so the bundle contents are defined once. A new `desktop-binary` CI job builds with it on
  macOS and Windows, and runs the result, on every PR. `.gitattributes` forces LF endings on shell
  scripts so Windows checkouts can run them.
- **The Linux build mounts the checkout read-only** and copies out only the finished binary.
- **A manual `workflow_dispatch` re-run now needs a tag at v0.4.4 or later.** Older tags lack the
  shared build scripts.
- `certifi` lock refresh (2026.10.18 → 2026.10.19, PYSEC-2026-4320). It isn't bundled in the binary.

---

## [0.4.3] — 2026-10-20

An npm-supply-chain release. The Python package is unchanged apart from its version.

### Security
- **The npm package's GitHub-download fallback now verifies the binary before running it.** The
  fallback runs only when the platform package (`@graphify-sf/cli-<os>-<arch>`) didn't install,
  for example with `--omit=optional` or a registry mirror without the `@graphify-sf` scope.
  Previously `download()` renamed whatever GitHub returned into `bin/` and executed it. A previously
  downloaded `bin/graphify-sf-bin` was also executed without any check. GitHub release assets can be
  replaced under an existing tag, so nothing pinned that binary.
  - The release workflow now records each binary's sha256 in `checksums.json`, which ships inside
    the npm tarball that lockfiles pin by integrity.
  - The download goes to a temp file private to that call, is hashed from the bytes on disk, and is
    refused on a mismatch or a missing entry; the temp file is deleted. Concurrent first runs can no
    longer interleave writes into a file another run already verified. Downloads are also capped at
    256 MB and aborted after 60 s without data.
  - A cached binary is re-checked before every use, and replaced if it doesn't match.
  - Install still never fails (`postinstall` exits 0), but the first-run path now refuses to
    execute an unverified binary. `GRAPHIFY_BIN` and pip/pipx remain the escape hatches.
  - `checksums.json` and `SHA256SUMS` are also attached to each GitHub release, for manual
    verification.
  - The normal install path was never affected.
  - Reported by the sf-cockpit maintainers.
- **npm packages are now published with npm Trusted Publishing (OIDC) and provenance.** The release
  workflow no longer uses a long-lived npm token. `npm view graphify-sf dist.attestations` is
  populated from this release on. Permissions are now set per job: only the publish job (in the `npm`
  environment) can request the OIDC token. The build jobs run third-party PyPI code and get only
  `contents: write`, and checkouts no longer keep the GitHub token in `.git/config`. Release tags
  must be plain semver before any script uses them, and runs for the same tag are serialized.
- **The main npm package now ships only `bin/graphify-sf.js` from `bin/`.** Previously it shipped
  the whole directory, so a locally downloaded binary could have been included in a manual
  `npm publish`.

### Fixed
- **Re-running the release workflow is now safe.** npm packages already on the registry at that
  exact version are skipped, and release binaries that already exist are kept rather than rebuilt
  over. PyInstaller builds aren't reproducible, so a rebuild would no longer match the published
  checksums. Before, a re-run after a partial publish failed on the first already-published platform
  package and never reached the main one, which is what happened with 0.4.2. A manual
  `workflow_dispatch` now also checks out the tag instead of `main`.
- **Fallback-download progress messages go to stderr instead of stdout.** On a first run they no
  longer mix into the CLI's output (e.g. `graphify-sf … | jq`) or into `runGraphify()`'s stdout when
  `stdio: "pipe"`.
- **The npm wrapper tests pass on macOS.** Two subpackage tests compared a `/var/...` temp path
  against its `/private/var/...` real path.

---

## [0.4.2] — 2026-10-20

A dependency-health release. It clears every known vulnerability in the locked dependency tree,
removes three dependencies that were never used, replaces the stale `graspologic` Leiden backend,
and fixes two optional-extra paths that were broken for fresh installs: `[claude]` on anthropic 1.x
and `[leiden]` since 0.4.0. CI on `main` had been red since v0.4.1 on the pip-audit job; it is green
again, and Dependabot now maintains `uv.lock`.

### Security
- **The locked dependency tree is free of known vulnerabilities again** (was 80 advisories across 12
  packages, per `pip-audit` over `uv export --all-extras`). 32 of them came from the unused `mcp`
  extra's tree (mcp, starlette, python-multipart, pyjwt, cryptography, pydantic-settings), which is gone.
  27 came from `pypdf`. The rest (pillow, urllib3, anyio, msgpack, pip) are lock-refreshed to patched
  versions.
- **`pypdf` floor raised to `>=6.19`** in `[docs]`/`[all]`. graphify-sf parses PDFs found in the scanned
  project, and 6.11 carried 27 advisories. The npm binaries were never affected: they exclude pypdf,
  python-docx and openpyxl from the bundle.

### Fixed
- **`[claude]` extraction works on anthropic 1.x.** anthropic 1.0 (2026-08-20) removed `temperature`
  from `messages.create()`, so every Claude call raised `TypeError` for anyone who installed
  `graphify-sf[claude]` after that date (the floor is unbounded). Temperature now travels in
  `extra_body`, the SDK's documented replacement, which also works on 0.x. The request on the wire is
  unchanged.
- **`[leiden]` clustering no longer crashes.** graspologic's `leiden()` rejects multigraphs with
  `ValueError`. Since 0.4.0, `cluster()` hands it the `MultiGraph` produced by `to_undirected()`, and only
  `ImportError` was caught. See the backend change under Changed.

### Changed
- **Leiden now runs on `graspologic-native` instead of `graspologic`.** It is the same Rust engine
  graspologic wrapped, with abi3 wheels for every Python ≥3.9, so `[leiden]` now works on Python
  3.13/3.14 too. The extra drops about 25 heavy transitive packages (gensim, numba, umap-learn,
  scikit-learn, statsmodels, POT, `future`, …) and its `numpy<2` pin; it still needs numpy and scipy.
  Parallel edges are now summed into one weighted edge per pair before the engine sees them, because the
  engine silently keeps only the first weight it sees for a pair. Results are seeded (`seed=42`, like
  Louvain) and relabelled in sorted-id order, so **Leiden communities are now reproducible across runs
  and processes.** graspologic's wrapper ran unseeded. Existing graspologic installs keep Leiden, since
  graspologic depends on graspologic-native; verified against graspologic-native 1.2.5, the declared
  floor, and 1.3.1. Louvain results still vary slightly between processes; that behaviour predates this
  release and is unchanged.
- **Three dead or retiring default LLM models replaced.** Each replacement was checked against the
  provider's own docs. To pin a different model, set the backend's model variable:
  `GRAPHIFY_SF_GEMINI_MODEL`, `GRAPHIFY_SF_BEDROCK_MODEL`, or the new `GRAPHIFY_SF_KIMI_MODEL`. The CLI
  has no `--model` flag.
  - **gemini:** `gemini-2.0-flash` (shut down 2026-06-01) → `gemini-3.6-flash`, Google's named replacement.
    Temperature is no longer sent, since Google advises keeping Gemini 3.x at its default and lower values
    can loop. Price $0.10/$0.40 → $0.75/$3.75 per 1M tokens. Google doubles it to $1.50/$7.50 on
    2027-01-01.
  - **kimi:** `kimi-k2-0711-preview` (discontinued 2026-05-25) → `kimi-k3`, Moonshot's replacement.
    K3 always reasons and does not take the K2.x-only `thinking` parameter, so the request hook is now
    model-aware. K2.x models (e.g. `GRAPHIFY_SF_KIMI_MODEL=kimi-k2.6`, the cheaper option at
    $0.95/$4.00) still get `thinking: disabled`. K3+ gets `reasoning_effort="low"`, because its default
    (`max`) is slow and costly for extraction. Other ids get neither setting. Price $0.74/$4.66 →
    $3.00/$15.00.
  - **bedrock:** `anthropic.claude-3-5-sonnet-20241022-v2:0` (Legacy, EOL 2026-11-13) →
    `us.anthropic.claude-sonnet-4-6`, the US geo inference profile. On-demand Sonnet 4.6 has no in-region
    endpoint in us-east-1, the default region. Callers outside the US should set
    `GRAPHIFY_SF_BEDROCK_MODEL` (e.g. `eu.` or `global.anthropic.claude-sonnet-4-6`). The CLI now warns
    once when a `us.` profile is used from a non-US `AWS_REGION`. Cost-estimate price $3.30/$16.50, which
    includes the 10% regional-endpoint premium.
  - **Upcoming:** `openai`'s default `gpt-4.1-mini` is deprecated, and OpenAI shuts it down on 2027-01-14.
    It is unchanged in this release.
- **The `[mcp]` extra is now empty.** `graphify-sf serve` has always implemented MCP's JSON-RPC stdio
  transport itself and never imported the `mcp` package. The extra is kept as an alias so existing
  `pip install graphify-sf[mcp]` commands keep working, and `[all]` no longer installs it.
- **SDK floors raised to the first releases with the APIs graphify-sf calls:** `openai>=1.58`
  (`reasoning_effort`, now always sent for Kimi K3; `max_completion_tokens` needs 1.45) and
  `boto3>=1.34.116` (bedrock-runtime `Converse`). Older versions satisfied the old floors but failed at
  call time. The real-SDK contract tests pass at exactly these floors and at anthropic 0.30.0.
- **The README backend table now lists each default model and its per-1M-token price** from `BACKENDS`.
  It replaces the old per-1k-files cost guesses, which weren't derived consistently.
- **openai 3.x / anthropic 1.x** (now the locked versions) use `httpx2`, which reads the operating
  system's certificate store instead of `certifi`. Behind a TLS-inspecting proxy you may need
  `SSL_CERT_FILE`.

### Removed
- **`datasketch` and `rapidfuzz` core dependencies.** Neither was imported anywhere. A plain
  `pip install graphify-sf` no longer pulls in numpy or scipy; the full pipeline, including `--update`,
  was verified in an environment without them. `[svg]` relied on scipy arriving through datasketch for
  its layout of 201–500-node graphs, so it now declares `scipy` itself.

### CI and maintenance
- Dependabot now uses the `uv` ecosystem, so it updates `uv.lock`. The old `pip` ecosystem ignored the
  lockfile, which is why the vulnerable pins went unfixed. Minor and patch updates are grouped.
- New `test-all-extras` CI job (Python 3.10 and 3.14) installs every extra, so the new real-SDK contract
  tests (`tests/test_llm_sdk_contract.py`), the real-Leiden test and the new SVG export tests run instead
  of being skipped. The job sets `GRAPHIFY_SF_FAIL_ON_SKIP=1`, so any skip there, including a
  module-level one, fails the build. The contract tests drive the actual anthropic, openai and boto3
  clients against a local HTTP server. A breaking SDK release therefore fails CI as soon as Dependabot
  proposes it for `uv.lock`; the existing fakes couldn't catch one.
- Python 3.14 added to the test matrix and classifiers.
- Actions: checkout v7, setup-python v7, setup-node v7 (Node 20, which is EOL, replaced by Node 24), and
  setup-uv pinned to `v10.3.0` (setup-uv no longer publishes moving major tags).
- Python 3.10 reached end of life this month. It is still supported in 0.4.x; dropping it is planned
  for 0.5.0.

### Verification
- 521 tests, up from 503 at 0.4.1. In the minimal (`dev`) environment on Python 3.10–3.14, 514 pass and
  the 7 optional-dependency tests skip by design. All 521 pass with every extra installed on 3.10 and
  3.14, with no skips allowed.
  `ruff check`/`ruff format --check` are clean, and `pip-audit` over the all-extras lock reports nothing.
- Each fix was reproduced before it was made: the anthropic 1.x `TypeError` against the real SDK, the
  `[svg]` scipy `ModuleNotFoundError` in an svg-only environment, and the Leiden fallback on pre-fix code.
  Each regression test fails on the pre-fix code. The end-to-end CLI build, `--update` and the
  `serve` JSON-RPC handshake were run on the fixture projects with and without the extras.

---

## [0.4.1] — 2026-07-14

A correctness- and honesty-focused release: closes several MultiDiGraph parallel-edge-drop gaps left
over from the 0.4.0 migration (including two introduced by this release's own new code, caught and
fixed during a multi-round adversarial review before shipping), hardens the Apex extractor against
comment/string false positives, normalizes LLM backend config drift, and fixes ambiguous doc-mention
resolution. Every fix below shipped with a regression test proven to fail on the pre-fix code.

### Fixed — MultiDiGraph parallel-edge drops (serve.py, merge-graphs, and the new bfs_impact tool)
- **MCP tools and the CLI's `path` command now read every parallel edge, not just the first.**
  `serve.py`'s `get_node`, `get_neighbors`, and `shortest_path`, plus `graphify-sf path`, previously
  called the single-edge `edge_data()` helper on the default MultiDiGraph, so a node pair with two
  relations (e.g. `queries` + `dml` to the same object) silently reported only one of them — the same
  class of bug the 0.4.0 MultiDiGraph migration fixed elsewhere, unfixed in the MCP/CLI layer until now.
  All four now use `edge_datas()` and surface every relation. `get_node`/`get_neighbors` may now return
  one entry per relation instead of one per neighbor (each entry still shaped
  `{id, label, sf_type, relation, confidence}`); `shortest_path`'s per-hop `relation`/`confidence`
  becomes a list when a hop has more than one parallel edge (a scalar for the common single-edge case).
  **If you consume these MCP tools, re-check any caller that assumed exactly one entry per neighbor.**
- **`merge-graphs`/`merge-driver` no longer drop parallel edges, on either axis.** The union previously
  went through a plain `nx.Graph()`, collapsing same-direction parallel edges (e.g. `queries` + `dml` on
  one pair) before the multigraph-aware rebuild ever ran; then, after being rewritten to preserve those,
  it dropped edges that shared a relation but differed only in `operation` (e.g. two `dml` edges, one
  `create` one `update`, on the same pair). The union now hashes the full edge identity (minus the
  per-graph `key`/`source_file` fields that legitimately vary across inputs), so every distinct parallel
  edge survives a 2- or 3-way merge while genuinely-identical duplicates (the base/ours/theirs case)
  still coalesce to one.
- **The new `bfs_impact` MCP tool (see Added) now reports every parallel relation to a neighbor.** Its
  first implementation stored one `{relation, confidence}` pair per neighbor id in its BFS accumulator,
  re-introducing — in code this same release added — the exact parallel-edge collapse fixed above for
  the other MCP tools. `relation`/`confidence` are now lists when a neighbor has more than one parallel
  edge (a scalar for the common single-edge case), mirroring `shortest_path`.

### Fixed — Apex extraction honesty (comments, strings, method scoping, generics)
- **Apex class extraction no longer treats commented-out or string-literal code as real.** `insert`/
  `update`/etc. inside `//`, `/* */`, or a string literal previously produced real edges to a nonexistent
  target; comments and string contents are now scrubbed before `extract_apex_class`'s DML, method-call,
  SOQL, `EventBus.publish`, and Custom Metadata/Setting-access extraction.
- **Known gap (disclosed, not fixed this release):** Apex HTTP-callout detection
  (`extract_apex_class`'s endpoint scan) and `extract_apex_trigger`'s call-scanning still read raw,
  unscrubbed source, so commented-out or string-embedded code in those two paths can still produce a
  phantom edge. Pre-existing, not introduced by the fix above; tracked for a future release.
- **Apex `calls` edges no longer leak across method boundaries.** A method's call-edge scan previously
  ran to end-of-file instead of to its own closing brace, so every method accumulated calls that
  actually belonged to methods below it in the same class.
- **Apex `implements` clauses with a generic argument list no longer split incorrectly.**
  `implements Comparator<Account, String>` previously split on the comma inside the generic brackets and
  emitted a bogus edge treating `String` as an interface.
- **Apex DML operand→type resolution is now scoped per method, not per class.** Two methods reusing the
  same local variable name with different declared types (e.g. `Account a` in one method, `Contact a` in
  another) previously collided via `dict.setdefault`, silently misattributing the second method's DML.

### Fixed — LLM backends, doc mentions, MCP robustness, --verbose accounting
- **LLM backend config drift across the 6 supported backends resolved.** OpenAI previously had no
  `max_tokens` entry and fell back to a hardcoded `8192` (half of every sibling backend's `16384`);
  Gemini silently ignored the documented `GRAPHIFY_SF_MAX_OUTPUT_TOKENS` env override; `temperature` was
  never passed to Claude's SDK call and was hardcoded (ignoring config) for Bedrock. All 6 backends now
  resolve `max_tokens`/`temperature` through the same codepath. Kimi's thinking-disable and Ollama's
  context-sizing quirks moved from inline branches to a data-driven per-backend hook with no behavior
  change (proven by regression test). **The `openai` backend's effective `max_tokens` changes from 8192
  to 16384** — this changes output size/cost for existing `--backend openai` users; not a silent change.
- **Doc/PDF cross-reference mentions no longer resolve to an arbitrary match when ambiguous.** When a
  mention's label matched multiple graph nodes, the resolver previously picked the first one arbitrarily
  (e.g. a `DocumentSection` heading could win over the real `CustomObject` it was named after). It now
  prefers non-document candidates, and falls back to emitting all remaining candidates at a reduced
  `INFERRED` confidence score when the ambiguity is real. A small denylist now filters common English
  words that happen to be PascalCase-shaped (suffixed names like `Account__c` always bypass it), and a
  mention inside a fenced or inline code span now gets a higher confidence score than one in bare prose.
- **MCP tool int arguments (`bfs_impact`'s `max_depth`/`limit` and others) no longer raise on
  non-numeric input.** A caller-supplied non-numeric value previously raised an uncaught `ValueError`;
  a new `_get_int` helper now degrades to the tool's default and clamps out-of-range values.
- **`--verbose` node accounting no longer mislabels retained nodes as stubs on `--update`.** Incremental
  mode merges with the entire prior `graph.json`, so a node carried over unchanged from a file no longer
  on disk was counted as a build-injected stub; the stub term now reports `n/a (incremental merge)` on
  the incremental path, matching the existing `n_pruned_edges` guard.

### Added
- **`bfs_impact` MCP tool** — a depth-bounded, direction-aware (`forward`/`reverse`/`both`) blast-radius
  traversal, EXTRACTED-edges-only by default (`include_inferred` opt-in), with `relation_filter`,
  `limit`/`truncated` reporting, and a `by_type` breakdown. Closes the gap between graphify-sf's own
  1-hop-only `get_neighbors`/`get_node` tools and the multi-hop impact analysis downstream consumers had
  to reimplement on top of raw `graph.json`.
- **`--verbose`/`-v` node-drop accounting** on build/update — prints
  `N extracted → M deduped-by-label (K merged) → +S stub → F final nodes (P dangling edge(s) pruned)` so
  the extract→dedup→build node-count pipeline is no longer opaque.

### Verification
- 503 tests (up from 451 at 0.4.0), `ruff check`/`ruff format --check` clean, zero new runtime
  dependencies. Every fix above was independently reproduced against a pre-fix checkout before and after
  the change, not just asserted by a passing test suite.

---

## [0.4.0]

### ⚠️ BREAKING CONTRACT CHANGE — graph.json is now a MultiDiGraph

**graph.json now declares `"multigraph": true`.** Every entry in `links` carries
a `"key"` integer. A single node-pair **may appear multiple times** in `links`,
each entry with a distinct `key` and its own `relation`. Downstream consumers that
assume "one edge per source→target pair" will silently read only the **first**
relation and drop the rest — a correctness regression, not a crash. **Every
consumer must switch from `find(…)` to `filter(…)` when reading `links`.**

This fulfils the planned 0.4.0 MultiGraph work noted in the 0.3.6 CHANGELOG.

#### Why the change is needed
`build_from_json` previously built an undirected simple `nx.Graph()` where a
node-pair holds ONE edge. Same-direction parallel relations — e.g. an Apex class
that BOTH `queries` AND `dml`-writes the same object — collapsed silently: the
second `add_edge` overwrote the first. On a real org this erases ~149
`{queries,dml}` pairs. The loss was invisible in graph.json (0 multi-relation
pairs ever survived).

#### What changes
- `build_from_json` / `build` / `build_merge_sf` now default to
  `multigraph=True`, constructing a `nx.MultiDiGraph` that stores **all**
  parallel directed edges without collision.
- The old `_RELATION_PRIORITY` collision path (kept for `multigraph=False`) is
  bypassed entirely for the default MultiDiGraph path.
- `node_link_data(G, edges="links")` serialises the MultiDiGraph natively; each
  link gains a `"key"` field. `node_link_graph` reconstructs the MultiDiGraph
  automatically when it sees `"multigraph": true`.
- Consumer query sites (`--explain --filter-relation`, Obsidian export, analysis)
  now iterate `edge_datas(G, u, v)` so all parallel relations are found, not just
  the first.

### Added (Epic A–F coverage breadth)
- Integration & external dependencies (A1–A8): HTTP callouts, Flow callouts,
  RemoteSiteSetting, ExternalDataSource/ExternalObject, PlatformEvent/CDC,
  Custom Metadata/Settings config reads, AuthProvider/CSP/CORS, Workflow outbound
  messages.
- Security & sharing (B1–B5): Org-Wide Defaults, SharingRules/SharingSets,
  PermSetGroup membership, Profile/PermSet userPermissions + tab/app visibility,
  RestrictionRule + Duplicate/MatchingRule.
- Automation completeness (C1–C4): WorkflowFieldUpdate/Task, ProcessBuilder
  distinction, Flow trigger completeness, ValidationRule standard field refs.
- UI layer → backend linkage (D1–D3): LWC schema/label/resource imports,
  Aura/VF controller linkage, FlexiPage Aura embeds + StaticResource/QuickAction/
  CustomTab-App edges.
- Data model completeness (E1–E3): FieldSet/GlobalValueSet, CompactLayout/
  ListView/RecordType inner refs, polymorphic lookups.
- Reporting & packaging (F1–F2): Report/Dashboard/ReportType extraction,
  Package/InstalledPackage nodes + namespace tagging.

### Fixed (cleanups)
- `EventBus` platform type no longer becomes a phantom `ApexClass` node when
  `EventBus.publish(...)` appears in Apex. `eventbus` is now in the keyword
  exclusion set so it is never treated as a user-defined class reference.
- `CustomField --uses--> GlobalValueSet` edge is now emitted exactly once per
  field even when the underlying XML has multiple `<valueSet>` elements.
- `ApexTrigger --subscribes--> PlatformEvent` edge is now emitted (in addition
  to the existing `triggers` edge) whenever a trigger fires on a `__e` object.

---

## [0.3.9] — 2026-06-16

### Changed
- **The prebuilt CLI binary now ships *inside* npm — `npm install` no longer makes a network request on the
  happy path.** Following the well-established esbuild/@swc/turbo pattern, the binary for each platform is
  published as a scoped subpackage (`@graphify-sf/cli-<plat>-<arch>`) and pulled in via
  `optionalDependencies` with `os`/`cpu` constraints. npm installs only the subpackage matching the host,
  so the binary arrives with the dependency tree itself — even on networks that block GitHub Releases.
  Verified end-to-end in a real consumer `node_modules` layout: postinstall is silent, exits 0, and makes
  zero network calls when the platform subpackage is present.
- Python package version bumped to 0.3.9 to keep PyPI, npm and the release tag in lockstep (no functional
  Python changes in this release; the distribution improvements are all in the npm wrapper).
- `lib/download.js` `ensureBinary()` resolution order is now: (1) `GRAPHIFY_BIN`, (2) the installed platform
  subpackage (new, no network), (3) a previously-downloaded binary in `bin/`, (4) GitHub Releases download.
- `install.js` postinstall short-circuits (no network) when a binary already resolves from the env override
  or a subpackage; the GitHub download remains a non-fatal last-resort fallback (the 0.3.8 `exit(0)`
  behaviour is preserved).

### Added
- `@graphify-sf/cli-{linux-x64,linux-arm64,darwin-x64,darwin-arm64,win32-x64}` scoped subpackages, each
  shipping the renamed prebuilt binary with the correct `os`/`cpu` so npm selects exactly one.
- `npm/scripts/build-subpackages.js` — deterministic, zero-dependency scaffolder that turns the release
  assets into the five subpackage directories (used by the release workflow; runnable locally).
- `release-binaries.yml` now downloads the release binaries, scaffolds the subpackages, publishes them
  (before the main package, which pins their exact versions), then stamps the version into the main
  package + its `optionalDependencies` and publishes it.
- npm regression tests for subpackage resolution, `ensureBinary()` precedence, and no-network postinstall.

### Release prerequisite (one-time)
- The `@graphify-sf` npm scope/org must exist and the `NPM_TOKEN` secret must be authorized to publish to
  it (`--access public`). Create the org on npmjs.com and grant the publish token access before cutting the
  0.3.9 release, otherwise the `Publish platform subpackages` step will 402/403 on first publish.

---

## [0.3.8] — 2026-06-16

### Fixed
- **A blocked or failed binary download during `npm install` no longer aborts the consumer's install.**
  The npm wrapper's `postinstall` hook fetches a prebuilt CLI binary from GitHub Releases. On locked-down
  corporate networks (proxy/firewall blocking GitHub, or a 404), the download would reject and the hook
  called `process.exit(1)`, which fails the entire `npm install` for every package depending on
  graphify-sf. The hook now always exits `0`: a failed pre-fetch is non-fatal, the binary is fetched
  lazily on first run instead, and a clear remediation message is printed (use `pipx install graphify-sf`,
  or set `GRAPHIFY_BIN` to an existing binary). Verified with a regression test that simulates a failed
  download and asserts the postinstall exit code is `0`.
- **Corrected the in-repo npm package version (`0.3.1` → `0.3.8`).** The download URL is derived from the
  package version; the stale `0.3.1` produced a guaranteed `404` against the `v0.3.1` release asset on any
  local/dev install of the wrapper. (Published installs were unaffected because the release workflow
  rewrites the version from the tag, but the drift was a latent footgun.)

### Added
- **`GRAPHIFY_BIN` environment variable** — point graphify-sf at an existing binary to bypass the download
  entirely (highest-priority resolution in `ensureBinary()`). The documented escape hatch for air-gapped or
  proxy-restricted environments.
- npm-side regression test suite (`npm/test/`, Node's built-in `node:test`, zero dependencies) covering the
  non-fatal postinstall behaviour and `GRAPHIFY_BIN` resolution precedence.

---

## [0.3.7] — 2026-06-14

### Fixed
- **macOS: parallel extraction no longer crashes the worker pool and silently truncates the graph.**
  The PyInstaller-frozen binary had no `multiprocessing.freeze_support()` call, so on macOS (and Windows),
  where the multiprocessing start method is **spawn**, each pool worker re-executed the binary with Python's
  internal bootstrap args (`-B --multiprocessing-fork <fd>`). The CLI argument parser intercepted those args
  first, rejected them (`error: unknown command '-B'`), and every worker died — leaving only the lightweight
  sequentially-extracted bundles (LWC/Aura/Document) and producing a severely truncated graph (e.g. 572
  nodes instead of ~9700, with **zero** CustomObject/CustomField/Flow). Linux was unaffected because it uses
  the `fork` start method (no re-exec). `freeze_support()` now runs first in the entry point, so spawn workers
  bootstrap correctly. Verified by building the frozen binary and running it under a forced `spawn` start
  method: full graph restored (9383 nodes, 658 objects, 3239 fields, 166 flows).
- **A failed worker pool no longer produces a silently-incomplete graph that exits 0.** Previously a
  `BrokenProcessPool` was caught per-future and swallowed, so the run continued with only partial results and
  still exited successfully. Any pool-level failure now aborts parallel mode and re-runs the **full**
  extraction sequentially, emitting a loud `WARNING: parallel worker pool failed — falling back to sequential`
  so the produced graph is always complete (just slower) and the degradation is visible.

### Added
- `GRAPHIFY_SF_MP_START` environment variable to override the multiprocessing start method
  (e.g. `GRAPHIFY_SF_MP_START=spawn`/`fork`) — primarily an escape hatch and a way to exercise the spawn
  re-exec path on Linux. Unset uses the platform default.

---

## [0.3.6] — 2026-06-14

### Added
- **`.gitignore` / `.forceignore` are now honored by default** to cut graph noise. Files matched by the
  project's `.gitignore` or `.forceignore` (deprecated metadata, queues, `__tests__`, jsconfig/eslint/ts
  scaffolding, build output, etc.) are skipped during the scan instead of becoming phantom nodes. Patterns
  are parsed with `pathspec` gitignore semantics — negation (`!keep`), anchored (`/foo`), directory
  (`foo/`), and `**` globs all behave the same as git and the `sf` CLI (the previous `.graphifysfignore`
  used `fnmatch`, which could not express these). Ignore files are discovered by walking **upward** from
  the scanned directory, so `graphify-sf force-app` still picks up the `.gitignore`/`.forceignore` at the
  project root. The existing `.graphifysfignore` is still applied, and the hardcoded `_SKIP_DIRS` floor
  (`.git`, `node_modules`, `.sfdx`, …) is unchanged.
- **`--include-ignored` flag** to opt out: scans every file regardless of `.gitignore`/`.forceignore` when
  you suspect a real metadata file was excluded.
- **Honest skip summary** printed after the scan, e.g.
  `skipped 57 files (.forceignore: 57) — use --include-ignored to include them`, so dropped files are
  never silent. (`detect()` now also returns `skipped_count`, `skipped_by_source`, and `respect_ignore`.)

### Fixed
- The post-scan log previously printed the raw `skipped` list object instead of a count
  (`… N skipped` now shows the actual number).
- **Distinct components with the same normalised label are no longer merged.** `deduplicate_by_label`
  collapsed any two nodes whose labels normalised the same — regardless of type — so an `ApexClass` and a
  similarly-named `LWCComponent`, or a `CustomObject` and its `CustomTab`/`Settings`/`PermissionSet`, were
  conflated into one node and their edges silently rewritten onto the wrong survivor. On a real 9k-node org
  this wrongly merged **83 node pairs**. Dedup is now gated on `sf_type`: only same-type nodes merge (the
  intended chunked-duplicate case still works), recovering those nodes and the object→field ownership edges
  that had been dropped (e.g. fields under a managed-package object whose label collided with a permission
  set).
- **Self-referencing lookup fields keep their `contains` ownership edge.** When a lookup/master-detail
  field points back at its own parent object, the object→field `contains` edge and the field→object
  `references` edge occupy the same undirected node-pair and one overwrote the other, leaving the field
  unattached to its object. The build now keeps the higher-priority relation on collision (`contains`
  outranks `references`), so `componentsOnObject`/`bfsImpact` see every field. Together with the dedup fix,
  object→field attachment on the test org went from 99.4% to **100%** (18 orphaned fields → 0). Preserving
  *both* relations on such pairs is the planned 0.4.0 MultiGraph work.

---

## [0.3.5] — 2026-06-13

### Fixed
- **Apex DML edges now work on real-world code.** The Apex DML → object `dml` edge feature added in
  0.3.4 silently produced **zero** edges on real Apex, because DML operands are almost always
  lowercase local variables (`insert c;`) and the edge-building guard only accepted operands whose
  name was already capitalized. Real classes with `insert`/`update`/`delete` statements therefore
  emitted no `dml` edges at all. The extractor now resolves the DML operand variable to its declared
  SObject type by scanning local variable declarations and method parameters (simple `Type var`,
  generic `List<Type>` / `Set<Type>` / `Map<K,Type>`, and parameters), and builds the `dml` edge to
  the resolved object (e.g. `Case c = new Case(); insert c;` → `class → object_case`,
  `operation="create"`, `confidence="INFERRED"`). Operands that cannot be resolved to a type are
  skipped rather than emitting a misleading edge to a variable name (honest INFERRED semantics
  preserved). Apex primitives (`String`, `Integer`, `Id`, etc.) are never treated as DML targets.
  A PascalCase operand that is itself a type name still works via a fallback path, so existing
  behavior is preserved.

  Note: in the built graph, multiple DML operations against the *same* object from one component are
  currently still merged into a single edge (the graph layer keeps one edge per source→target pair).
  Exposing every write operation as its own independently-locatable edge is planned as a follow-up
  graph-model upgrade.

---

## [0.3.4] — 2026-06-13

### Added
- **Apex DML edges now preserve the write operation.** Apex → object `dml` edges now carry
  an `operation` field derived from the DML verb (`insert`→`create`, `update`→`update`,
  `delete`→`delete`, plus the SF-native `upsert` / `merge` / `undelete` preserved as-is rather
  than forced into CRUD). The edge relation stays `dml` (unchanged) and confidence stays
  `INFERRED` — the DML target is a variable name that can't always be statically resolved to an
  object type, and that honesty label is unchanged. Deduplication is now by `(object, operation)`
  so a class that both inserts and updates the same object yields two distinct edges instead of
  one collapsed `dml` edge. This mirrors the flow record-op change in 0.3.3, so both major write
  paths (Flow and Apex) now expose read/write operation semantics to downstream consumers.
  SOQL `queries` edges are unchanged (they already carry read semantics).

---

## [0.3.3] — 2026-06-13

### Added
- **Flow record operations now preserve read/write semantics.** Flow → object edges from
  record operations (`recordLookups` / `recordCreates` / `recordUpdates` / `recordDeletes`)
  now carry an `operation` field (`read` / `create` / `update` / `delete`). The edge relation
  stays `references` (unchanged — that generic relation is reused by many extractors), so all
  existing consumers that filter by relation are unaffected; consumers that need to tell reads
  from writes can read the new field. Deduplication is now by `(object, operation)` instead of
  by object alone, so a flow that both reads and updates the same object yields two distinct
  edges instead of one collapsed reference. This lets downstream answer precise questions like
  "which flows *write* (update/create/delete) object X" rather than only "which flows touch X".

---

## [0.3.2] — 2026-06-12

### Added
- **npm distribution — install without Python.** `graphify-sf` is now installable from npm
  (`npm install graphify-sf` / `pnpm add graphify-sf`). A postinstall step downloads a
  self-contained, per-platform binary (built with PyInstaller) from the matching GitHub Release,
  so Node consumers can use the tool with no Python on the machine. Supported platforms:
  linux x64/arm64, macOS x64/arm64, Windows x64.
- **Programmatic JS API.** `require("graphify-sf").runGraphify(sfdxPath, { outDir })` spawns the
  binary (`<path> --out <outDir> --no-viz`) and resolves `{ code, graphJsonPath }`, so a Node
  daemon can drive the core static-extraction path directly. Also exports `ensureBinary()` and
  `binaryPath()`. The binary is downloaded lazily on first use when a package manager skips
  postinstall scripts (e.g. pnpm's default `ignore-scripts`), and any download failure throws
  a loud, explicit error rather than failing silently.
- **Release automation for binaries + npm.** The same `release: published` event now also builds
  the per-platform binaries (5-leg matrix), uploads them to the Release, and publishes the npm
  wrapper. The version is sourced from the release tag (single source of truth) — both the bundled
  binary and the npm package read it.

### Fixed
- **Frozen-binary version reporting.** The PyInstaller binary now reports its real version instead
  of `dev`, via a version-resolution fallback chain (`importlib.metadata` → bundled `_version.py`
  → `GRAPHIFY_SF_VERSION` env → `dev`). Source/PyPI installs are unaffected.
- **CI dependency scan no longer fails on transient `pip` advisories.** The security-scan job now
  upgrades `pip` in its environment before running `pip-audit`, so a freshly-published advisory
  against the bundled `pip` (which is not a project dependency) no longer reds every PR.

---

## [0.3.1] — 2026-06-04

### Fixed
- **Scaffolding directories no longer pollute the graph.** Detection now skips agentic-tooling
  and repo-meta directories (`.agents`, `.claude`, `.cursor`, `.github`, `.omc`, etc.) that hold
  skill templates and sample `.cls` files but no real org metadata. On a large real org this
  removed ~2,100 phantom nodes (18% of the graph). `.graphifysfignore` overrides still apply.
- **Reference-file nodes now carry a real `sf_type`.** Document, PDF, and image file nodes are
  typed `Document`; headings and in-document sub-nodes are typed `DocumentSection` (previously
  `None`, which made them invisible to type-filtered queries).
- **FlexiPage record pages now link to their object.** `extract_flexipage` reads `<sobjectType>`
  and emits a `record_page_for` (EXTRACTED) edge to the target object, and no longer emits noise
  `contains` edges for standard (non-`c:`) components. Previously all FlexiPage nodes were isolated.
- **Corrected the repo URLs in package metadata.** The GitHub username was misspelled in
  `pyproject.toml` project URLs, the CHANGELOG compare links, `SECURITY.md`, the issue-template
  config, and the `AGENTS.md` block emitted by `graphify-sf agents install`. They now all point at
  `github.com/raykuonz/graphify-sf`.

### Docs
- Added a **"Why this exists"** positioning section and a **"Maturity & limitations"** section to
  the README, documenting the EXTRACTED-vs-INFERRED provenance model, the `calls`-edge
  false-positive rate, and the static-only scope honestly.

---

## [0.3.0] — 2026-05-21

### Added

#### Edge extraction improvements
- Record-Triggered Flows now emit `triggers` edges to the target object with `EXTRACTED` confidence
- Flows emit `invokes` edges for subflow references and `calls` edges for Apex action calls
- Custom Fields emit `references` (Lookup) and `master_detail` (MasterDetail) edges to target objects
- ValidationRule formula fields emit `INFERRED references` edges to the fields they reference
- Agentforce: `GenAiPlannerBundle` local actions parsed as inline `GenAiFunction` nodes; `conversationDefinitionPlanners` XML path supported for `BotVersion` planner references; `PromptTemplate` `flexTemplateActionCalls` create reference edges
- `build.py` exports `_resolve_apex_calls`, `_derive_object_edges`, and `_ensure_stub_nodes` for use in the extract pipeline

### Fixed
- Standard-object edges (Lead, Account, etc.) were incorrectly downgraded from `EXTRACTED` to `INFERRED` confidence because `_ensure_stub_nodes` ran after `_resolve_cross_references`; ordering is now correct
- Apex `calls` edges had ~96% false-positive rate from local variable method calls; new `_looks_like_apex_class()` heuristic reduces noise to ~36%
- Pinned `idna>=3.15` to resolve CVE-2026-45409 (transitive via `requests`)

### Changed
- 65 new tests → 268 total (up from 203); new `test_extract_pipeline.py` with regression test for the stub-node ordering fix

---

## [0.2.0] — 2026-05-14

### Added

#### Reference file support
- Detect and index non-Salesforce reference files co-existing in SFDX repos
- **Documents** (`.md`, `.mdx`, `.txt`, `.rst`, `.html`) — headings extracted as sub-nodes; Salesforce component name mentions create `references` edges
- **PDFs** (`.pdf`) — text extracted via `pypdf`; SF name mentions detected
- **Spreadsheets** (`.xlsx`) — structural nodes: workbook → sheet → named table → column headers; content converted to markdown sidecar
- **Word documents** (`.docx`) — converted to markdown sidecar via `python-docx`, then processed as document
- **Images** (`.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.svg`) — metadata node, no text extraction
- Office file sidecar conversion to `graphify-sf-out/converted/` (stable SHA-256 filename)
- New optional extra `graphify-sf[docs]` for `pypdf`, `python-docx`, `openpyxl`
- Graceful degradation: missing optional libraries skip files with a warning, never crash
- `detect()` returns new `doc_files` key; `detect_incremental()` tracks doc file changes

---

## [0.1.0] — 2026-05-12

### Added

#### Core pipeline
- Full offline SFDX metadata extraction — no org connection, no Salesforce CLI required
- Two-pass extraction: per-file structural pass + cross-file reference resolution
- `EXTRACTED` / `INFERRED` / `AMBIGUOUS` confidence tags on every edge
- Community detection via Louvain (default) and optional Leiden algorithm
- Plain-language `GRAPH_REPORT.md` with god nodes, surprising connections, and suggested questions
- Incremental updates (`--update`) with SHA-256 file hash manifest
- Dry-run diff with `check-update` (exits 1 if changes exist — CI-friendly)
- Parallel extraction with `--max-workers`

#### Supported metadata types
- `ApexClass`, `ApexTrigger`, `ApexMethod` — Apex source with SOQL, DML, callout, extends/implements extraction
- `Flow` — Flow/Process Builder with subflow, object, and field references
- `CustomObject`, `CustomField`, `ValidationRule`, `RecordType`, `Layout`
- `LWCBundle`, `AuraBundle` — component controller and child-component references
- `Profile`, `PermissionSet` — object/field/class permission edges
- `CustomLabel`, `NamedCredential`, `ExternalService`, `CustomMetadata`
- `Bot`, `BotVersion`, `GenAiPlugin`, `GenAiFunction`, `GenAiPlannerBundle`, `AiAuthoringBundle`, `PromptTemplate` — full Agentforce metadata graph

#### Export formats
- Interactive force-directed HTML (`graph.html`) with search, community filter, node inspector
- GraphRAG-ready JSON (`graph.json`) with node/edge provenance and community assignments
- D3 collapsible tree (`export tree`)
- Mermaid call-flow diagram (`export callflow-html`)
- Static SVG graph image (`export svg` — requires `[svg]` extra)
- Obsidian vault (`export obsidian`)
- GraphML for Gephi / yEd (`export graphml`)
- Neo4j Cypher statements + direct push (`export cypher` / `export neo4j`)
- Agent-crawlable Markdown wiki (`export wiki`)
- Graph merge (`merge-graphs`) with deduplication and re-clustering

#### Exploration CLI
- `query` — BFS/DFS traversal with token budget
- `explain` — full node details with `--relation` filter (no cap when filtered)
- `path` — shortest path between two metadata nodes
- `stats` — type distribution, edge relations, degree stats, density

#### LLM semantic extraction
- Six backends: Claude, Gemini, Kimi K2, OpenAI, AWS Bedrock, Ollama
- Auto-detect backend from available API keys (`--backend auto`)
- Adaptive retry with exponential back-off on rate-limit errors (429)
- Configurable token budget per chunk (`--token-budget`)

#### Integrations
- Agentic skill for Claude Code, Cursor, Codex, Kiro, Gemini CLI, aider, Copilot, and 10+ more IDEs
- `--link` flag for symlinked multi-IDE skill install
- AGENTS.md enforcement block (`agents install`) for always-on graph-first agent behavior
- CLAUDE.md block (`claude install`) for Claude Code
- Git post-commit + post-checkout hooks for automatic background rebuilds
- Git merge driver for conflict-free `graph.json` merges
- MCP stdio server with 8 tools and 6 resources
- File watcher with debounce and incremental rebuild
- `.graphifysfignore` for exclude patterns (gitignore syntax)

[Unreleased]: https://github.com/raykuonz/graphify-sf/compare/v0.6.1...HEAD
[0.7.0]: https://github.com/raykuonz/graphify-sf/compare/v0.6.2...v0.7.0
[0.6.2]: https://github.com/raykuonz/graphify-sf/compare/v0.6.1...v0.6.2
[0.6.1]: https://github.com/raykuonz/graphify-sf/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/raykuonz/graphify-sf/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/raykuonz/graphify-sf/compare/v0.4.7...v0.5.0
[0.4.7]: https://github.com/raykuonz/graphify-sf/compare/v0.4.6...v0.4.7
[0.4.6]: https://github.com/raykuonz/graphify-sf/compare/v0.4.5...v0.4.6
[0.4.5]: https://github.com/raykuonz/graphify-sf/compare/v0.4.4...v0.4.5
[0.4.4]: https://github.com/raykuonz/graphify-sf/compare/v0.4.3...v0.4.4
[0.4.3]: https://github.com/raykuonz/graphify-sf/compare/v0.4.2...v0.4.3
[0.4.2]: https://github.com/raykuonz/graphify-sf/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/raykuonz/graphify-sf/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/raykuonz/graphify-sf/compare/v0.3.9...v0.4.0
[0.3.9]: https://github.com/raykuonz/graphify-sf/compare/v0.3.8...v0.3.9
[0.3.8]: https://github.com/raykuonz/graphify-sf/compare/v0.3.7...v0.3.8
[0.3.7]: https://github.com/raykuonz/graphify-sf/compare/v0.3.6...v0.3.7
[0.3.6]: https://github.com/raykuonz/graphify-sf/compare/v0.3.5...v0.3.6
[0.3.5]: https://github.com/raykuonz/graphify-sf/compare/v0.3.4...v0.3.5
[0.3.4]: https://github.com/raykuonz/graphify-sf/compare/v0.3.3...v0.3.4
[0.3.3]: https://github.com/raykuonz/graphify-sf/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/raykuonz/graphify-sf/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/raykuonz/graphify-sf/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/raykuonz/graphify-sf/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/raykuonz/graphify-sf/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/raykuonz/graphify-sf/releases/tag/v0.1.0
