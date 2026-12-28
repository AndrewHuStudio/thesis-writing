"""Read the current task snapshot. Core owns access, freshness and atomic writes."""
from core.contracts import Result
from .inputs import checked, record


def require_current(work, **expected):
    for key, version in expected.items():
        current = work.versions.get(key, 0)
        detail = {"key": key, "requested": version, "current": current, "owner": work.role}
        if not current or key not in work.data:
            return Result(detail, error="missing_dependency")
        if version != current:
            return Result(detail, error="stale_version")
    return None


def _commission(args, work):
    project = work.data.get("project")
    if not (project and project.get("commission") and project.get("layout_site")
            and work.versions.get("project")):
        return Result({"key": "project", "owner": "Lead"}, error="missing_dependency")
    return Result({"project": project, "versions": work.versions, "revision": work.data.get("revision")})


commission = checked("read_commission", "读取本轮原始委托、场地、版本和当前退修意见。",
                     record(), _commission, inputs=("project",), history=("revision",))


def issues_for_ids(items, prefix):
    seen = set()
    for i, item in enumerate(items):
        key = item["id"]
        if key in seen:
            yield dict(path=f"{prefix}[{i}].id", code="duplicate", id=key)
        seen.add(key)
