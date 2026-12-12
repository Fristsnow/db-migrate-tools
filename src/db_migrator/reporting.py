from decimal import Decimal

import sqlalchemy as sa

from .core.pipeline import Pipeline
from .database.keys import fetch_rows, fingerprint, pick, typed
from .extractors import read_page
from .relations import Resolver


def orphans(conn, table):
    counts = {}
    for constraint in table.foreign_key_constraints:
        parent = constraint.referred_table.alias()
        pairs = [(fk.parent, parent.c[fk.column.name]) for fk in constraint.elements]
        join = table.outerjoin(parent, sa.and_(*(a == b for a, b in pairs)))
        stmt = (
            sa.select(sa.func.count())
            .select_from(join)
            .where(*(a.is_not(None) for a, b in pairs), pairs[0][1].is_(None))
        )
        counts[",".join(a.name for a, b in pairs)] = conn.scalar(stmt)
    return counts


def verify_task(manager, binding, sample=None):
    task = binding.task
    repo = manager.repo
    pipeline = Pipeline(binding, Resolver(manager.plan, repo), verify=True)
    cursor = None
    expected = found = invalid = mismatches = checked = read = 0
    totals = {k: [Decimal(0), Decimal(0)] for k in task.validation.sum_fields}

    def fail(*_):
        nonlocal invalid
        invalid += 1

    with manager.source.connect() as src, manager.target.connect() as dst:
        while rows := read_page(src, binding.query, task, cursor):
            cursor = pick(rows[-1], task.source.cursor)
            read += len(rows)
            items = pipeline.prepare(dst, rows, fail, fail)
            expected += len(items)
            names = task.target.primary_key
            keys = {tuple(item.key[k] for k in names) for item in items if item.existing}
            actual = {
                tuple(row[k] for k in names): row
                for row in fetch_rows(dst, binding.target, names, keys)
            }
            for item in items:
                for key, pair in totals.items():
                    pair[0] += Decimal(str(item.data[key] or 0))
                row = actual.get(tuple(item.key[k] for k in names))
                if not item.existing or row is None:
                    continue
                found += 1
                for key, pair in totals.items():
                    pair[1] += Decimal(str(row[key] or 0))
                if sample is None or checked < sample:
                    checked += 1
                    fields = task.validation.compare_fields or item.data.keys()
                    predicted = {k: typed(binding.target.c[k], item.data[k]) for k in fields}
                    if fingerprint(predicted) != fingerprint(pick(row, fields)):
                        mismatches += 1
        mapped = dst.scalar(
            sa.select(sa.func.count())
            .select_from(repo.mapping)
            .where(repo.where(repo.mapping, task.id))
        )
        pending = dst.scalar(
            sa.select(sa.func.count())
            .select_from(repo.deferred)
            .where(repo.where(repo.deferred, task.id))
        )
        errors = len(repo.pending_errors(dst, task.id))
        broken = orphans(dst, binding.target)
        ok = (
            found == mapped == expected
            and not (pending or errors or invalid or mismatches or any(broken.values()))
            and all(a == b for a, b in totals.values())
        )
        return {
            "ok": ok,
            "source": read,
            "expected": expected,
            "mapped": mapped,
            "found": found,
            "invalid": invalid,
            "checked": checked,
            "mismatches": mismatches,
            "open_errors": errors,
            "pending": pending,
            "orphans": broken,
            "sums": {k: {"expected": str(a), "actual": str(b)} for k, (a, b) in totals.items()},
        }
