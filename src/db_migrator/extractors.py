import operator

import sqlalchemy as sa

from .database.keys import pick, typed


def condition(table, f):
    col = table.c[f.field]
    op = f.operator
    if op in ("is_null", "is_not_null"):
        return col.is_(None) if op == "is_null" else col.is_not(None)
    if op in ("in", "not_in"):
        expr = col.in_([typed(col, value) for value in f.value])
        return expr if op == "in" else ~expr
    return getattr(operator, op)(col, typed(col, f.value))


def source_query(conn, task, sql):
    spec = task.source
    if sql:
        with conn.execute(sa.text(f"SELECT * FROM (\n{sql}\n) AS src WHERE 1=0")) as result:
            names = list(result.keys())
        if len(set(names)) != len(names):
            raise ValueError(f"{task.id} 查询列名重复")
        table = sa.text(sql).columns(*(sa.column(k) for k in names)).subquery("src")
    else:
        table = sa.Table(spec.table, sa.MetaData(), autoload_with=conn, resolve_fks=False)
    for f in spec.filters:
        if f.field not in table.c:
            raise ValueError(f"{task.id} 过滤列不存在 {f.field}")
    return sa.select(table).where(*(condition(table, f) for f in spec.filters))


def read_page(conn, query, task, cursor):
    columns = query.selected_columns
    names = task.source.cursor
    order = [columns[k] for k in names]
    if cursor is not None:
        prefix = []
        terms = []
        for col in order:
            value = typed(col, cursor[col.name])
            terms.append(sa.and_(*prefix, col > value))
            prefix.append(col == value)
        query = query.where(sa.or_(*terms))
    size = task.options.batch_size
    rows = [dict(r) for r in conn.execute(query.order_by(*order).limit(size + 1)).mappings()]
    if len(rows) > size:
        if pick(rows[-1], names) == pick(rows[-2], names):
            raise ValueError(f"{task.id} 游标重复")
        rows.pop()
    return rows
