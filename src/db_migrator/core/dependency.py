from graphlib import CycleError, TopologicalSorter


class DependencyResolver:
    def resolve(self, tasks: dict[str, list[str]]) -> list[str]:
        for name, dependencies in tasks.items():
            if missing := set(dependencies) - tasks.keys():
                raise ValueError(f"{name} 未定义或未启用的依赖 {sorted(missing)}")
        try:
            return list(TopologicalSorter(tasks).static_order())
        except CycleError as exc:
            raise ValueError(f"迁移任务存在循环依赖 {exc.args[1]}") from exc
