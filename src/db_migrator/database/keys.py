import json
from datetime import date, datetime, time
from decimal import Decimal
from hashlib import sha256
from itertools import batched
from uuid import UUID

import sqlalchemy as sa


def normalize(value):
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("无效的十进制数")
        # Decimal.normalize() can round long IDs to the ambient decimal precision.
        digits = format(value, "f") if value else "0"
        return digits.rstrip("0").rstrip(".") if "." in digits else digits
    if isinstance(value, UUID):
        return str(value)
    raise TypeError("不支持的键类型")


def serialize_key(key):
    return json.dumps(
        key,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
        default=normalize,
    )


def fingerprint(value):
    return sha256(serialize_key(value).encode()).hexdigest()


def pick(row, names):
    return {k: row[k] for k in names}


def typed(column, value):
    if value is None:
        return None
    try:
        kind = column.type.python_type
    except (NotImplementedError, AttributeError):
        return value
    if isinstance(value, str):
        if kind in (datetime, date, time):
            return kind.fromisoformat(value)
        if kind in (UUID, Decimal, int, float):
            return kind(value)
    if kind is int and isinstance(value, bool):
        # MySQL reflects BOOLEAN as TINYINT(1), and returns 0/1 on reads.
        return int(value)
    if kind is Decimal and isinstance(value, (int, float)):
        return Decimal(str(value))
    if kind is bool and value in (0, 1):
        return bool(value)
    if kind is str and isinstance(value, (int, UUID, Decimal)):
        return str(value)
    return value


def decode_key(table, data):
    return {k: typed(table.c[k], v) for k, v in json.loads(data).items()}


def match(table, values):
    return sa.and_(*(table.c[k] == v for k, v in values.items()))


def fetch_rows(conn, table, names, values, size=500):
    """Read a batch by scalar or composite key without N+1 queries."""
    cols = [table.c[k] for k in names]
    for group in batched(set(values), min(size, max(1, 900 // len(cols)))):
        condition = (
            cols[0].in_([key[0] for key in group])
            if len(cols) == 1
            else sa.tuple_(*cols).in_(group)
        )
        yield from conn.execute(sa.select(table).where(condition)).mappings()
