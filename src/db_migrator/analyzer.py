from difflib import SequenceMatcher

import sqlalchemy as sa

from .transformers import check_uuid_column


def inspect_database(engine):
    inspector = sa.inspect(engine)
    return {
        name: [
            {"name": c["name"], "type": str(c["type"]), "nullable": c["nullable"]}
            for c in inspector.get_columns(name)
        ]
        for name in inspector.get_table_names()
    }


def compare(source, target, source_table, target_table, *, uuid4_fields=()):
    old = sa.Table(source_table, sa.MetaData(), autoload_with=source, resolve_fks=False)
    new = sa.Table(target_table, sa.MetaData(), autoload_with=target, resolve_fks=False)
    generated = {}
    if unknown := set(uuid4_fields) - set(new.c.keys()):
        raise ValueError(f"未找到指定的 UUID 目标字段 {sorted(unknown)}")
    for name in uuid4_fields:
        if new.c[name].foreign_keys:
            raise ValueError(f"{name} 是外键，应配置 relations 引用父记录")
        column_type = new.c[name].type
        compact = isinstance(column_type, sa.String) and column_type.length == 32
        params = {"format": "hex"} if compact else {}
        check_uuid_column(new.c[name], **params)
        generated[name] = {"name": "uuid4", "params": params} if params else {"name": "uuid4"}

    def score(a, b):
        if a.name == b.name:
            return 1.0
        if a.primary_key and b.primary_key and len(old.primary_key) == len(new.primary_key) == 1:
            return 0.95
        if a.comment and a.comment == b.comment:
            return 0.9
        return (
            SequenceMatcher(
                None, a.name.lower().replace("_", ""), b.name.lower().replace("_", "")
            ).ratio()
            * 0.85
        )

    pairs = sorted(
        ((score(a, b), a, b) for a in old.c for b in new.c), key=lambda p: p[0], reverse=True
    )
    matches = {}
    used = set()
    for confidence, a, b in pairs:
        if confidence >= 0.55 and a.name not in used and b.name not in matches:
            matches[b.name] = a
            used.add(a.name)
    rows = []
    fields = []
    for b in new.c:
        a = matches.get(b.name)
        if b.name in generated:
            # Use the source key as input for new columns with no name match.
            keys = list(old.primary_key.columns.keys())
            if a is not None:
                inputs = {"source": a.name}
            elif keys:
                inputs = {"sources": keys}
            else:
                raise ValueError(f"{b.name} 没有匹配的源字段或源主键")
            fields.append({**inputs, "target": b.name, "transforms": [generated[b.name]]})
        elif a is not None:
            fields.append({"source": a.name, "target": b.name})
        rows.append(
            {
                "source": a.name if a is not None else None,
                "target": b.name,
                "old_type": str(a.type) if a is not None else None,
                "new_type": str(b.type),
                "review": "外键"
                if b.foreign_keys
                else "主键"
                if b.primary_key
                else "缺少映射"
                if a is None
                else "确认映射",
            }
        )
    rows.extend(
        {
            "source": a.name,
            "target": None,
            "old_type": str(a.type),
            "new_type": None,
            "review": "未使用",
        }
        for a in old.c
        if a.name not in used
    )
    draft = {
        "id": target_table,
        "draft": True,
        "source": {
            "type": "table",
            "table": source_table,
            "primary_key": list(old.primary_key.columns.keys()),
        },
        "target": {"table": target_table, "primary_key": list(new.primary_key.columns.keys())},
        "fields": fields,
    }
    return rows, draft
