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


transform_registry = Registry()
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
