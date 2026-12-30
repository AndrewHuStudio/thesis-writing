"""Shared role tool. Only the first successful read of a version is offered."""
from core.contracts import Result, Tool
from core.schema import record


INDEPENDENT_ORGANIZATION = "依据当前房表和行程独立设计组织，说明未采用预测的理由并核验接面与入口"


def _commission(args, work):
    project = work.data.get("project")
    if not (project and project.get("commission") and (project.get("layout_site") or project.get("source_sha256"))
            and work.versions.get("project")):
        return Result({"key": "project", "owner": "Lead"}, error="missing_dependency")
    return Result({"project": project, "versions": work.versions, "revision": work.data.get("revision")})


commission = Tool("read_commission", "读取本轮原始委托、场地、版本和当前退修意见。",
                  record(), _commission, inputs=("project",), history=("revision",),
                  once_per_version=("project", "revision"))
