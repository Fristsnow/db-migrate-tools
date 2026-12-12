from collections import defaultdict

import sqlalchemy as sa

from .core import registry
from .database.keys import decode_key, fetch_rows, fingerprint, match, typed
from .mappers.field import RecordError, SkipRecord
from .schemas.relation import ConstantRelation, CustomRelation, IdRelation, LookupRelation


def missing(rel):
    if rel.on_missing == "default":
        return rel.default
    if rel.on_missing == "null":
        return None
    error = SkipRecord if rel.on_missing == "skip_record" else RecordError
    raise error("RELATION_NOT_FOUND", rel.target, "relation")


def reference_hash(plan, rel, row):
    values = [row[k] for k in rel.sources]
    if len(values) == 1 and values[0] in rel.root_values:
        return None
    if any(v is None for v in values):
        if not rel.required:
            return None
        return ""
    ref = plan.tasks[rel.reference_task]
    return fingerprint(dict(zip(ref.record_key, values, strict=True)))


def lookup_values(conn, table, names, values, return_field, size, simulated=()):
    found = defaultdict(list)
    for row in fetch_rows(conn, table, names, values, size):
        found[tuple(row[k] for k in names)].append(row[return_field])
    for row in simulated:
        key = tuple(row.get(k) for k in names)
        if key in values and row[return_field] not in found[key]:
            found[key].append(row[return_field])
    return found


def lookup_one(values, rel):
    if len(values) > 1:
        raise RecordError("MULTIPLE_MATCHES", rel.target, "relation")
    return values[0] if values else missing(rel)


class Resolver:
    def __init__(self, plan, repo, simulate=False, has_metadata=True):
        self.plan = plan
        self.repo = repo
        self.simulate = simulate
        self.has_metadata = has_metadata
        self.memory = defaultdict(dict)
        self.pending = []
        self.simulated = defaultdict(list)
        self.referenced_tasks = {
            r.reference_task
            for task in plan.tasks.values()
            for r in task.relations
            if isinstance(r, IdRelation)
        }
        self.lookup_tables = {
            r.lookup.table
            for t in plan.tasks.values()
            for r in t.relations
            if isinstance(r, LookupRelation)
        }

    def mappings(self, conn, task_id, keys):
        keys = set(keys)
        size = self.plan.tasks[task_id].options.relation_lookup_batch_size
        found = self.repo.mappings(conn, task_id, keys, size) if self.has_metadata else {}
        if self.simulate:
            cache = self.memory[task_id]
            found.update((k, cache[k]) for k in keys if k in cache)
        return found

    def preload(self, conn, binding, rows, verify):
        task = binding.task
        result = {}
        for rel in task.relations:
            if isinstance(rel, IdRelation) and (verify or rel.phase == "immediate"):
                keys = {reference_hash(self.plan, rel, row) for row in rows}
                result[rel.target] = self.mappings(conn, rel.reference_task, keys - {None, ""})
            if isinstance(rel, LookupRelation):
                table = binding.lookups[rel.target]
                names = [t for s, t in rel.pairs]
                values = {tuple(row[s] for s, t in rel.pairs) for row in rows}
                result[rel.target] = lookup_values(
                    conn,
                    table,
                    names,
                    values,
                    rel.lookup.return_field,
                    task.options.relation_lookup_batch_size,
                    self.simulated[table.name],
                )
        return result

    def resolve(self, rel, row, cache, pending, verify):
        if isinstance(rel, ConstantRelation):
            return rel.constant
        if isinstance(rel, CustomRelation):
            value = registry.relations.execute(rel.name, row.copy(), **rel.params)
            return missing(rel) if value is None and rel.required else value
        if isinstance(rel, LookupRelation):
            key = tuple(row[s] for s, t in rel.pairs)
            if None in key and not rel.required:
                return None
            return lookup_one(cache[rel.target].get(key, []), rel)
        digest = reference_hash(self.plan, rel, row)
        if digest is None:
            return None
        if not digest:
            return missing(rel)
        if rel.phase == "deferred" and not verify:
            pending[rel.target] = digest
            return None
        ref = cache[rel.target].get(digest)
        return ref[rel.reference_field] if ref and rel.reference_field in ref else missing(rel)

    def remember(self, task, items):
        for item in items:
            if task.id in self.referenced_tasks:
                self.memory[task.id][item.digest] = item.mapped_values
            if task.target.table in self.lookup_tables:
                self.simulated[task.target.table].append(item.data)
            for name, digest in item.pending.items():
                self.pending.append((task.id, name, digest))

    def backfill(self, engine, binding):
        task = binding.task
        table = binding.target
        queue = self.repo.deferred
        for rel in task.deferred:
            if self.simulate:
                hashes = {
                    key
                    for tid, field, key in self.pending
                    if tid == task.id and field == rel.target
                }
                with engine.connect() as conn:
                    refs = self.mappings(conn, rel.reference_task, hashes)
                    if any(rel.reference_field not in refs.get(key, {}) for key in hashes):
                        missing(rel)
                continue
            condition = sa.and_(self.repo.where(queue, task.id), queue.c.field == rel.target)
            while True:
                with engine.begin() as conn:
                    rows = (
                        conn.execute(
                            queue.select().where(condition).limit(min(task.options.batch_size, 500))
                        )
                        .mappings()
                        .all()
                    )
                    if not rows:
                        break
                    refs = self.mappings(
                        conn, rel.reference_task, (r["reference_hash"] for r in rows)
                    )
                    for row in rows:
                        ref = refs.get(row["reference_hash"])
                        value = (
                            ref[rel.reference_field]
                            if ref and rel.reference_field in ref
                            else missing(rel)
                        )
                        update = (
                            table.update()
                            .where(match(table, decode_key(table, row["target_key"])))
                            .values({rel.target: typed(table.c[rel.target], value)})
                        )
                        if conn.execute(update).rowcount != 1:
                            raise RecordError("TARGET_MISSING", rel.target, "deferred")
                    conn.execute(
                        queue.delete().where(
                            condition, queue.c.source_hash.in_([r["source_hash"] for r in rows])
                        )
                    )
