"""Preserve the original project for identity, publication and geometry."""

from hashlib import sha256
from os.path import abspath
from pathlib import Path

from core.data import decode, require
from shared.spatial.site import check_boundaries


def intake(brief, site=None):
    def read(path, allowed):
        path = Path(abspath(path))
        require(path.suffix.lower() in allowed and path.resolve() == path and path.is_file()
                and path.stat().st_size <= 200_000, "invalid_source")
        return path.read_bytes()

    raw = read(brief, {".md", ".txt"})
    project = dict(commission=raw.decode("utf-8"), source_sha256=sha256(raw).hexdigest())
    if site:
        project["layout_site"] = decode(read(site, {".json"}))
    return {"project": parse({"project": project})}


def parse(payload):
    require(type(payload) is dict and set(payload) == {"project"}, "expected_project")
    project = payload["project"]
    require(type(project) is dict and set(project) in (
        {"commission", "layout_site"}, {"commission", "source_sha256"},
        {"commission", "source_sha256", "layout_site"}), "invalid_project")
    text = project["commission"]
    require(type(text) is str and text.strip(), "empty_commission")
    if "source_sha256" in project:
        require(project["source_sha256"] == sha256(text.encode()).hexdigest(), "source_changed")
        if "layout_site" not in project:
            return project
    site = project["layout_site"]
    require(type(site) is dict and set(site) - {"column_grid"} == {"units", "redline", "buildable", "entrances"}
            and site["units"] == "m", "invalid_site")
    grid = site.get("column_grid", {})
    require(type(grid) is dict and set(grid) <= {"max_span", "column_size"}
            and all(type(number) in (int, float) and 0 < number <= 1e9 for number in grid.values()),
            "invalid_column_grid")
    check_boundaries(site)
    return project
