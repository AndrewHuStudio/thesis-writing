"""Preserve the original project for identity, publication and geometry."""

from core.data import require
from core.site import check_boundaries


def parse(payload):
    require(type(payload) is dict and set(payload) == {"project"}, "expected_project")
    project = payload["project"]
    require(type(project) is dict and set(project) == {"commission", "layout_site"}, "invalid_project")
    text = project["commission"]
    require(type(text) is str and text.strip(), "empty_commission")
    site = project["layout_site"]
    require(type(site) is dict and set(site) - {"column_grid"} == {"units", "redline", "buildable", "entrances"}
            and site["units"] == "m", "invalid_site")
    grid = site.get("column_grid", {})
    require(type(grid) is dict and set(grid) <= {"max_span", "column_size"}
            and all(type(number) in (int, float) and 0 < number <= 1e9 for number in grid.values()),
            "invalid_column_grid")
    check_boundaries(site)
    return project
