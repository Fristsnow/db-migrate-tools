import re

from db_migrator.core.registry import register_hook, register_transform


@register_transform("normalize_phone")
def normalize_phone(value):
    return None if value is None else re.sub(r"[\s-]", "", str(value)) or None


@register_transform("normalize_legacy_username")
def normalize_legacy_username(value, *, prefix=""):
    return None if value is None else prefix + str(value).strip().lower()


@register_hook("user_enrichment")
def user_enrichment(record):
    if record["display_name"] == "":
        record["display_name"] = record["username"]
