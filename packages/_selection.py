import os


def select(kind, registry, default):
    name = os.getenv(f"{kind}_PROVIDER") or default
    if name not in registry:
        raise ValueError(f"未知 {kind} provider，可选值 {', '.join(registry)}")
    return name, registry[name]
