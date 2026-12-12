from db_migrator.core.registry import transform_registry
from db_migrator.schemas.field import FieldMapping


class RecordError(ValueError):
    """Only constant error codes and schema names may be persisted."""

    def __init__(self, code, field=None, stage="mapping"):
        self.code, self.field, self.stage = code, field, stage
        super().__init__(f"{stage} {code} {field or ''}".strip())


class SkipRecord(RecordError):
    pass


def map_value(row, field: FieldMapping):
    if field.sources:
        value = [row[k] for k in field.sources]
    elif field.source:
        value = row[field.source]
    else:
        value = field.constant
    if field.dictionary is not None and value is not None:
        key = str(value)
        if key in field.dictionary:
            value = field.dictionary[key]
        elif field.on_unmapped == "default":
            value = field.default
        elif field.on_unmapped == "error":
            raise RecordError("UNMAPPED_VALUE", field.target)
    for transform in field.transforms:
        value = transform_registry.execute(transform.name, value, **transform.params)
    if value is None:
        value = field.default
    if value is None and field.required:
        raise RecordError("REQUIRED", field.target)
    return value


class FieldMapper:
    def map_record(self, source_record, fields, *, existing=None, generated=None):
        if generated is None:
            generated = transform_registry.generated_fields(fields)
        result = {}
        for field in fields:
            try:
                if existing is not None and field.target in generated:
                    if field.target not in existing:
                        raise RecordError("MISSING_GENERATED_VALUE", field.target)
                    result[field.target] = existing[field.target]
                else:
                    result[field.target] = map_value(source_record, field)
            except RecordError:
                raise
            except Exception as exc:
                raise RecordError("TRANSFORM_FAILED", field.target, "transform") from exc
        return result
