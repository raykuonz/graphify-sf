import re
from urllib.parse import urlparse


def make_sf_id(*parts: str) -> str:
    combined = "_".join(p.strip("_. ") for p in parts if p)
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", combined)
    return cleaned.strip("_").lower()


def apex_class_id(class_name: str) -> str:
    return make_sf_id("apex", class_name)


def apex_method_id(class_name: str, method_name: str) -> str:
    return make_sf_id("method", class_name, method_name)


def object_id(object_name: str) -> str:
    return make_sf_id("object", object_name)


def field_id(object_name: str, field_name: str) -> str:
    return make_sf_id("field", object_name, field_name)


def flow_id(flow_name: str) -> str:
    return make_sf_id("flow", flow_name)


def lwc_id(component_name: str) -> str:
    return make_sf_id("lwc", component_name)


def aura_id(component_name: str) -> str:
    return make_sf_id("aura", component_name)


def profile_id(name: str) -> str:
    return make_sf_id("profile", name)


def permset_id(name: str) -> str:
    return make_sf_id("permset", name)


def layout_id(name: str) -> str:
    return make_sf_id("layout", name)


def page_id(name: str) -> str:
    return make_sf_id("page", name)


def label_id(name: str) -> str:
    return make_sf_id("label", name)


def trigger_id(name: str) -> str:
    return make_sf_id("trigger", name)


def bot_id(name: str) -> str:
    return make_sf_id("bot", name)


def bot_version_id(bot_name: str, version_name: str) -> str:
    return make_sf_id("botversion", bot_name, version_name)


def gen_ai_plugin_id(name: str) -> str:
    return make_sf_id("genaiplugin", name)


def gen_ai_function_id(name: str) -> str:
    return make_sf_id("genaifunction", name)


def gen_ai_planner_id(name: str) -> str:
    return make_sf_id("genaiplanner", name)


def prompt_template_id(name: str) -> str:
    return make_sf_id("prompttemplate", name)


def omni_script_id(name: str) -> str:
    return make_sf_id("omniscript", name)


def omni_ip_id(name: str) -> str:
    return make_sf_id("omniip", name)


def omni_card_id(name: str) -> str:
    return make_sf_id("omnicard", name)


def omni_data_transform_id(name: str) -> str:
    return make_sf_id("omnidatatransform", name)


def digital_experience_bundle_id(name: str) -> str:
    return make_sf_id("digitalexperiencebundle", name)


def experience_bundle_id(name: str) -> str:
    return make_sf_id("experiencebundle", name)


def digital_experience_config_id(name: str) -> str:
    return make_sf_id("digitalexperienceconfig", name)


def digital_experience_item_id(workspace: str, content_type: str, api_name: str) -> str:
    short_type = content_type[len("sfdc_cms__") :] if content_type.startswith("sfdc_cms__") else content_type
    return make_sf_id("dxp", workspace, short_type, api_name)


def message_channel_id(name: str) -> str:
    return make_sf_id("messagechannel", name)


def custom_permission_id(name: str) -> str:
    return make_sf_id("custompermission", name)


def external_credential_id(name: str) -> str:
    return make_sf_id("externalcredential", name)


def email_template_id(name: str) -> str:
    return make_sf_id("emailtemplate", name)


def platform_event_channel_id(name: str) -> str:
    return make_sf_id("platformeventchannel", name)


def platform_event_channel_member_id(name: str) -> str:
    return make_sf_id("platformeventchannelmember", name)


def gen_ai_prompt_template_id(name: str) -> str:
    return make_sf_id("genaiprompttemplate", name)


def translations_id(lang: str) -> str:
    return make_sf_id("translations", lang)


def service_channel_id(name: str) -> str:
    return make_sf_id("servicechannel", name)


def service_presence_status_id(name: str) -> str:
    return make_sf_id("servicepresencestatus", name)


def skill_id(name: str) -> str:
    return make_sf_id("skill", name)


def entitlement_process_id(name: str) -> str:
    return make_sf_id("entitlementprocess", name)


def milestone_type_id(name: str) -> str:
    return make_sf_id("milestonetype", name)


def platform_event_subscriber_config_id(name: str) -> str:
    return make_sf_id("platformeventsubscriberconfig", name)


_HOST_RE = re.compile(r"[a-z0-9.-]+|[0-9a-f:]+")


def endpoint_host(url: str) -> str | None:
    """The host of an ``http(s)`` URL, or None when it cannot be stated with certainty.

    Rejects anything the id scheme would conflate or that parsers disagree on: merge fields, percent-escapes,
    backslashes, spaces, non-ASCII (IDN) hosts. A trailing dot is dropped (``api.example.com.`` is the same host).
    """
    if "\\" in url or " " in url.strip():
        return None
    try:
        host = urlparse(url.strip()).hostname
    except ValueError:
        return None
    if not host:
        return None
    host = host.rstrip(".")
    return host if host and _HOST_RE.fullmatch(host) else None
