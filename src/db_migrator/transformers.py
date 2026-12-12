import json
from datetime import datetime
from decimal import Decimal, localcontext
from zoneinfo import ZoneInfo

from .core.registry import register_transform


@register_transform("trim")
def trim(value):
    return None if value is None else str(value).strip()


@register_transform("lowercase")
def lowercase(value):
    return None if value is None else str(value).lower()


@register_transform("uppercase")
def uppercase(value):
    return None if value is None else str(value).upper()


@register_transform("concat")
def concat(value, *, separator="", ignore_null=True):
    return separator.join(str(v) for v in value if v is not None or not ignore_null)


@register_transform("split")
def split(value, *, separator=",", index=0):
    return None if value is None else str(value).split(separator)[index]


@register_transform("to_int")
def to_int(value):
    return None if value is None else int(value)


@register_transform("to_decimal")
def to_decimal(value, *, factor="1", scale=None):
    if value is None:
        return None
    number, multiplier = Decimal(str(value)), Decimal(str(factor))
    if not number.is_finite() or not multiplier.is_finite():
        raise ValueError("invalid decimal")
    with localcontext() as context:
        context.prec = max(
            context.prec, len(number.as_tuple().digits) + len(multiplier.as_tuple().digits)
        )
        result = number * multiplier
        if scale is None:
            return result
        context.prec = max(context.prec, result.adjusted() + scale + 2)
        return result.quantize(Decimal(1).scaleb(-scale))


@register_transform("to_bool")
def to_bool(value):
    if value is None:
        return None
    return {"1": True, "true": True, "0": False, "false": False}[str(value).strip().lower()]


@register_transform("parse_json")
def parse_json(value):
    return json.loads(value) if isinstance(value, str) else value


@register_transform("parse_datetime")
@register_transform("to_datetime")
def parse_datetime(value, *, format=None, source_timezone=None, target_timezone=None):
    if value is None:
        return None
    if not isinstance(value, datetime):
        value = datetime.strptime(value, format) if format else datetime.fromisoformat(value)
    if value.tzinfo is None and source_timezone:
        value = value.replace(tzinfo=ZoneInfo(source_timezone))
    if target_timezone:
        if value.tzinfo is None:
            raise ValueError("缺少源时区")
        value = value.astimezone(ZoneInfo(target_timezone))
    return value
