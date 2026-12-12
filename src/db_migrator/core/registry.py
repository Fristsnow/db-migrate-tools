from collections.abc import Callable
from inspect import signature


class Registry:
    def __init__(self) -> None:
        self.functions: dict[str, Callable] = {}

    def register(self, name):
        def decorator(func):
            if name in self.functions:
                raise ValueError(f"插件重复注册 {name}")
            self.functions[name] = func
            return func

        return decorator

    def get(self, name):
        if name not in self.functions:
            raise ValueError(f"插件未注册 {name}")
        return self.functions[name]

    def check(self, name, *args, **kwargs):
        try:
            signature(self.get(name)).bind(*args, **kwargs)
        except TypeError as exc:
            raise ValueError(f"插件 {name} 参数不匹配 {exc}") from exc

    def execute(self, name, *args, **kwargs):
        return self.get(name)(*args, **kwargs)


class TransformRegistry(Registry):
    """Field transforms may opt into persisting their output with the ID mapping."""

    def __init__(self) -> None:
        super().__init__()
        self.generate_once: set[str] = set()
        self.target_checks: dict[str, Callable] = {}

    def register(self, name, *, generate_once=False, validate_target=None):
        register = super().register(name)

        def decorator(func):
            register(func)
            if generate_once:
                self.generate_once.add(name)
            if validate_target:
                self.target_checks[name] = validate_target
            return func

        return decorator

    def generated_fields(self, fields):
        return {
            field.target
            for field in fields
            if any(step.name in self.generate_once for step in field.transforms)
        }

    def validate_field(self, field):
        for index, step in enumerate(field.transforms):
            self.check(step.name, None, **step.params)
            if step.name in self.generate_once and index != len(field.transforms) - 1:
                raise ValueError(f"{field.target} 的一次性生成器必须是最后一个转换步骤")


transform_registry = TransformRegistry()
hooks = Registry()
validators = Registry()
handlers = Registry()
relations = Registry()
generators = Registry()

register_transform = transform_registry.register
register_hook = hooks.register
register_validator = validators.register
register_handler = handlers.register
register_relation = relations.register
register_id = generators.register
