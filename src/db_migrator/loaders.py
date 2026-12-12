import sqlalchemy as sa

from .core import registry
from .database.keys import fetch_rows, match, pick, serialize_key
from .mappers.field import RecordError


def upsert_keys(conn, binding, items):
    """Resolve business-key conflicts without ever replacing an existing primary key."""
    spec = binding.task.target
    names = spec.conflict_keys
    keys = {}
    for item in items:
        try:
            key = tuple(item.data[k] for k in names)
        except KeyError as exc:
            raise RecordError("NO_CONFLICT_KEY", stage="write") from exc
        if None in key or key in keys:
            raise RecordError("AMBIGUOUS_CONFLICT_KEY", stage="write")
        keys[key] = item
    updates = set()
    for row in fetch_rows(conn, binding.target, names, keys):
        key = tuple(row[k] for k in names)
        if key not in keys:
            raise RecordError("COLLATION_MISMATCH", stage="write")
        item = keys[key]
        pk = pick(row, spec.primary_key)
        if item.existing and serialize_key(pk) != serialize_key(
            pick(item.existing, spec.primary_key)
        ):
            raise RecordError("MAPPING_CONFLICT", stage="write")
        # A business-key upsert must not rotate identifiers already in use.
        if not item.existing:
            for name in binding.generated:
                if row[name] is not None:
                    item.data[name] = item.generated[name] = row[name]
        item.key = pk
        item.data.update(pk)
        updates.add(item.digest)
    return updates


def write(conn, binding, items):
    if not items:
        return
    task = binding.task
    spec = task.target
    table = binding.target
    updates = upsert_keys(conn, binding, items) if spec.write_mode == "upsert" else set()
    inserts = []
    for item in items:
        if item.existing or spec.write_mode == "update" or item.digest in updates:
            where = match(table, item.key)
            values = {k: v for k, v in item.data.items() if k not in item.key}
            if values:
                matched = conn.execute(table.update().where(where).values(**values)).rowcount == 1
            else:
                matched = conn.execute(sa.select(table).where(where)).first() is not None
            if not matched:
                raise RecordError("TARGET_MISSING", stage="write")
        elif not item.key:
            # Use the actual returned key, never extrapolate from the first ID of a batch.
            result = conn.execute(table.insert().values(**item.data))
            pk = result.inserted_primary_key[0]
            if pk is None:
                raise RecordError("NO_GENERATED_KEY", stage="write")
            item.key = {spec.primary_key[0]: pk}
            item.data.update(item.key)
        else:
            inserts.append(item.data)
    if inserts:
        if task.options.enable_bulk_insert and all(r.keys() == inserts[0].keys() for r in inserts):
            conn.execute(table.insert(), inserts)
        else:
            for row in inserts:
                conn.execute(table.insert().values(**row))
    if task.handler:
        for item in items:
            registry.handlers.execute(task.handler, conn, item.raw.copy(), item.data.copy())
