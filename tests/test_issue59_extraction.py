"""Regression tests for issue #59 (Apex & FlexiPage extraction gaps).

Covers:
1. ``Database.*`` method-form DML (insert/update/upsert/delete/merge/undelete).
2. Custom Metadata ``X__mdt.getAll()`` config-read edges.
3. Apex → CustomField ``references`` edges (explicit ``Object.Field__c`` and
   resolved ``var.Field__c`` only; never standard fields or unresolved receivers).
4. FlexiPage bare component names linked to local ``lwc/<name>`` bundles only
   when the bundle exists in the scanned project.
"""

from __future__ import annotations

from pathlib import Path

from graphify_sf.build import build_from_json
from graphify_sf.detect import detect
from graphify_sf.extract import extract
from graphify_sf.extract._ids import field_id, lwc_id, make_sf_id, object_id
from graphify_sf.extract.apex import extract_apex_class
from graphify_sf.extract.config import extract_flexipage

FIXTURES = Path(__file__).parent / "fixtures"


def _run_extract(fixture_name: str) -> dict:
    detection = detect(FIXTURES / fixture_name)
    return extract(detection, parallel=False)


# ---------------------------------------------------------------------------
# Gap 1: Database.* DML
# ---------------------------------------------------------------------------


def test_gap1_database_dml_all_verbs_from_fixture():
    """Database.insert/update/upsert/delete/merge/undelete produce dml edges from real fixture."""
    cls_path = FIXTURES / "issue59_database_dml/force-app/main/default/classes/SecureAccountWriter.cls"
    result = extract_apex_class(cls_path)

    dml_edges = [e for e in result["edges"] if e.get("relation") == "dml"]
    got = {(e["target"], e.get("operation")): e for e in dml_edges}

    expected = {
        (object_id("Account"), "create"),
        (object_id("Account"), "update"),
        (object_id("Opportunity"), "upsert"),
        (object_id("Case"), "delete"),
        (object_id("Account"), "merge"),
        (object_id("Lead"), "undelete"),
    }
    assert set(got) == expected
    for edge in got.values():
        assert edge["confidence"] == "INFERRED"
        assert edge["confidence_score"] == 0.7


def test_gap1_database_dml_negative_unresolvable_arguments_emit_no_edge(tmp_path):
    """Method calls, literals, Ids, undeclared vars, and PascalCase constants emit NO dml edge."""
    cls = tmp_path / "DynamicDml.cls"
    cls.write_text(
        """\
public class DynamicDml {
    public void run(Id recordId, List<Id> recordIds, SObject genericRec) {
        Database.insert(fetchRecords(), AccessLevel.USER_MODE);
        Database.update(Helper.getAccounts(), false);
        Database.delete('001000000000001AAA', false);
        Database.delete(recordId, false);
        Database.delete(recordIds, false);
        Database.upsert(genericRec, false);
        Database.insert(unknownVar, AccessLevel.USER_MODE);
        Database.insert(new Account(Name = 'Inline'), AccessLevel.USER_MODE);
        Database.insert(NULL, false);
    }
}
""",
        encoding="utf-8",
    )

    result = extract_apex_class(cls)
    dml_edges = [e for e in result["edges"] if e.get("relation") == "dml"]
    assert dml_edges == []


def test_gap1_database_dml_dedups_with_statement_dml_and_resolves_class_field(tmp_path):
    """Class-level SObject field resolves inside methods and dedups with statement DML."""
    cls = tmp_path / "FieldDml.cls"
    cls.write_text(
        """\
public class FieldDml {
    private Account targetAcc;

    public void save() {
        insert targetAcc;
        Database.insert(targetAcc, AccessLevel.USER_MODE);
        Database.update(targetAcc, AccessLevel.USER_MODE);
    }
}
""",
        encoding="utf-8",
    )

    result = extract_apex_class(cls)
    dml_edges = [e for e in result["edges"] if e.get("relation") == "dml"]
    assert [(e["target"], e["operation"]) for e in dml_edges] == [
        (object_id("Account"), "create"),
        (object_id("Account"), "update"),
    ]


# ---------------------------------------------------------------------------
# Gap 2: Custom Metadata getAll()
# ---------------------------------------------------------------------------


def test_gap2_cmdt_getall_from_fixture():
    """X__mdt.getAll() emits the same reads_config (INFERRED) edge as getInstance()."""
    cls_path = FIXTURES / "issue59_cmdt_getall/force-app/main/default/classes/FeatureFlagReader.cls"
    result = extract_apex_class(cls_path)

    reads = [e for e in result["edges"] if e.get("relation") == "reads_config"]
    assert len(reads) == 1
    assert reads[0]["source"] == "apex_featureflagreader"
    assert reads[0]["target"] == make_sf_id("custommetadata", "Feature_Flag__mdt")
    assert reads[0]["confidence"] == "INFERRED"


def test_gap2_cmdt_getall_negative_non_mdt_and_comments_emit_no_edge(tmp_path):
    """Non-__mdt getAll(), non-matching __mdt methods, and commented/quoted calls emit NO reads_config edge."""
    cls = tmp_path / "NoCmdt.cls"
    cls.write_text(
        """\
public class NoCmdt {
    public void run() {
        // Fake_Config__mdt.getAll();
        String s = 'Quoted_Config__mdt.getAll()';
        Account.getAll();
        RegularHelper.getAll();
        Feature_Flag__mdt.customStaticHelper();
    }
}
""",
        encoding="utf-8",
    )

    result = extract_apex_class(cls)
    reads = [e for e in result["edges"] if e.get("relation") == "reads_config"]
    assert reads == []


# ---------------------------------------------------------------------------
# Gap 3: Apex → CustomField edges
# ---------------------------------------------------------------------------


def test_gap3_apex_custom_field_edges_from_fixture():
    """Explicit Object.Field__c (EXTRACTED) and resolved var.Field__c (INFERRED) produce references edges."""
    ext = _run_extract("issue59_apex_fields")
    edges = [
        e for e in ext["edges"] if e.get("source") == "apex_accountstatusupdater" and e.get("relation") == "references"
    ]
    by_target = {e["target"]: e for e in edges}

    status_fid = field_id("Account", "Status__c")
    tier_fid = field_id("Account", "Tier__c")
    assert set(by_target) == {status_fid, tier_fid}
    assert by_target[status_fid]["confidence"] == "EXTRACTED"
    assert by_target[tier_fid]["confidence"] == "INFERRED"

    # Both edges survive graph construction and connect to real CustomField nodes
    G = build_from_json(ext)
    assert G.has_edge("apex_accountstatusupdater", status_fid)
    assert G.has_edge("apex_accountstatusupdater", tier_fid)
    # Standard field Name must never produce a field node
    assert field_id("Account", "Name") not in G.nodes()


def test_gap3_apex_field_negative_standard_unresolved_and_chained_emit_no_edge(tmp_path):
    """Standard fields, unresolved variables, relationship traversals, and comments emit NO field edges/nodes."""
    cls = tmp_path / "NoCustomFields.cls"
    cls.write_text(
        """\
public class NoCustomFields {
    public void run(Account acc) {
        acc.Name = 'Acme';
        acc.BillingCity = 'Sydney';
        String s = Account.Name;
        String u = mystery.Status__c;
        String r1 = acc.Parent__r.Status__c;
        String r2 = Account__r.Status__c;
        String r3 = acc.Parent.Status__c;
        // acc.Commented__c = 'x';
        String lit = 'acc.InString__c';
        List<Account> q = [SELECT Id, Parent.Region__c, Owner.Dept__c FROM Account];
    }
}
""",
        encoding="utf-8",
    )

    result = extract_apex_class(cls)
    ref_edges = [e for e in result["edges"] if e.get("relation") == "references"]
    assert ref_edges == []
    assert not any(n.get("sf_type") == "CustomField" for n in result["nodes"])


def test_gap3_apex_field_for_loop_and_namespaced_object(tmp_path):
    """Enhanced for-loop variables and managed-package SObject names resolve unambiguously."""
    cls = tmp_path / "LoopFields.cls"
    cls.write_text(
        """\
public class LoopFields {
    public void run(List<Contact> contacts) {
        for (Contact con : contacts) {
            con.Score__c = 42;
        }
        Schema.SObjectField f = acme__Invoice__c.acme__Total__c;
    }
}
""",
        encoding="utf-8",
    )

    result = extract_apex_class(cls)
    by_target = {e["target"]: e for e in result["edges"] if e.get("relation") == "references"}
    assert set(by_target) == {
        field_id("Contact", "Score__c"),
        field_id("acme__Invoice__c", "acme__Total__c"),
    }
    assert by_target[field_id("Contact", "Score__c")]["confidence"] == "INFERRED"
    assert by_target[field_id("acme__Invoice__c", "acme__Total__c")]["confidence"] == "EXTRACTED"


# ---------------------------------------------------------------------------
# Gap 4: FlexiPage bare local LWC components
# ---------------------------------------------------------------------------


def test_gap4_flexipage_bare_local_lwc_from_fixture():
    """Bare FlexiPage component links to local lwc/<name> (INFERRED) only when bundle exists."""
    fp_path = (
        FIXTURES
        / "issue59_flexipage_bare_lwc/force-app/main/default/flexipages/Account_Summary_Page.flexipage-meta.xml"
    )
    direct = extract_flexipage(fp_path)
    contains_direct = [e for e in direct["edges"] if e.get("relation") == "contains"]
    assert len(contains_direct) == 1
    assert contains_direct[0]["target"] == lwc_id("accountSummaryWidget")
    assert contains_direct[0]["confidence"] == "INFERRED"

    # Full pipeline: edge survives into graph.json and _bare_components is cleaned up
    ext = _run_extract("issue59_flexipage_bare_lwc")
    fp_node = next(n for n in ext["nodes"] if n["id"] == "flexipage_account_summary_page")
    assert "_bare_components" not in fp_node

    contains_full = [
        e
        for e in ext["edges"]
        if e.get("source") == "flexipage_account_summary_page" and e.get("relation") == "contains"
    ]
    assert len(contains_full) == 1
    assert contains_full[0]["target"] == lwc_id("accountSummaryWidget")
    assert contains_full[0]["confidence"] == "INFERRED"

    G = build_from_json(ext)
    assert G.has_edge("flexipage_account_summary_page", lwc_id("accountSummaryWidget"))
    assert lwc_id("missingExternalWidget") not in G.nodes()


def test_gap4_flexipage_bare_component_without_bundle_and_non_local_namespaces_emit_no_edge(tmp_path):
    """Bare component without a local bundle and non-local namespaces produce NO contains edge."""
    fp_dir = tmp_path / "force-app" / "main" / "default" / "flexipages"
    fp_dir.mkdir(parents=True)
    fp = fp_dir / "NoLocalLwc.flexipage-meta.xml"
    fp.write_text(
        """\
<?xml version="1.0" encoding="UTF-8"?>
<FlexiPage xmlns="http://soap.sforce.com/2006/04/metadata">
    <flexiPageType>RecordPage</flexiPageType>
    <flexiPageRegions>
        <itemInstances>
            <componentInstance><componentName>orphanBareComponent</componentName></componentInstance>
            <componentInstance><componentName>flexipage:tabset</componentName></componentInstance>
            <componentInstance><componentName>force:highlightsPanel</componentName></componentInstance>
            <componentInstance><componentName>lightning:path</componentName></componentInstance>
            <componentInstance><componentName>aura:component</componentName></componentInstance>
            <componentInstance><componentName>community:themeLayout</componentName></componentInstance>
            <componentInstance><componentName>runtime_sales_activities:activityPanel</componentName></componentInstance>
            <componentInstance><componentName>runtime_sales_merge</componentName></componentInstance>
            <componentInstance><componentName>pkg__managedWidget</componentName></componentInstance>
        </itemInstances>
    </flexiPageRegions>
</FlexiPage>
""",
        encoding="utf-8",
    )

    direct = extract_flexipage(fp)
    assert [e for e in direct["edges"] if e.get("relation") == "contains"] == []

    ext = extract(detect(tmp_path), parallel=False)
    assert [e for e in ext["edges"] if e.get("relation") == "contains"] == []


def test_gap4_flexipage_bare_lwc_across_package_directories(tmp_path):
    """Bare component in one package directory resolves to an LWC bundle in another package directory."""
    fp_dir = tmp_path / "packages" / "ui" / "main" / "default" / "flexipages"
    fp_dir.mkdir(parents=True)
    (fp_dir / "CrossPkg_Page.flexipage-meta.xml").write_text(
        """\
<?xml version="1.0" encoding="UTF-8"?>
<FlexiPage xmlns="http://soap.sforce.com/2006/04/metadata">
    <flexiPageType>AppPage</flexiPageType>
    <flexiPageRegions>
        <itemInstances>
            <componentInstance><componentName>sharedChart</componentName></componentInstance>
            <componentInstance><componentName>nonExistent</componentName></componentInstance>
        </itemInstances>
    </flexiPageRegions>
</FlexiPage>
""",
        encoding="utf-8",
    )

    lwc_dir = tmp_path / "packages" / "core" / "main" / "default" / "lwc" / "sharedChart"
    lwc_dir.mkdir(parents=True)
    (lwc_dir / "sharedChart.js").write_text(
        "import { LightningElement } from 'lwc';\nexport default class SharedChart extends LightningElement {}\n",
        encoding="utf-8",
    )

    ext = extract(detect(tmp_path), parallel=False)
    contains = [
        e for e in ext["edges"] if e.get("source") == "flexipage_crosspkg_page" and e.get("relation") == "contains"
    ]
    assert len(contains) == 1
    assert contains[0]["target"] == lwc_id("sharedChart")
    assert contains[0]["confidence"] == "INFERRED"
