"""Read the current task snapshot. Core owns access, freshness and atomic writes."""
from core.contracts import Result


def require_current(work, **expected):
    for key, version in expected.items():
        current = work.versions.get(key, 0)
        detail = {"key": key, "requested": version, "current": current, "owner": work.role}
        if not current or key not in work.data:
            return Result(detail, error="missing_dependency")
        if version != current:
            return Result(detail, error="stale_version")
    return None


def issues_for_ids(items, prefix):
    seen = set()
    for i, item in enumerate(items):
        key = item["id"]
        if key in seen:
            yield dict(path=f"{prefix}[{i}].id", code="duplicate", id=key)
        seen.add(key)
