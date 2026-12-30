"""Preserve the original project for identity, publication and geometry."""

from hashlib import sha256
from os.path import abspath
from pathlib import Path

from core.data import decode, require
from shared.spatial.site import check_boundaries


def _read(path, limits):
    path = Path(abspath(path))
    suffix = path.suffix.lower()
    require(suffix in limits and path.resolve() == path and path.is_file()
            and path.stat().st_size <= limits[suffix], "invalid_source")
    with path.open("rb") as stream:
        raw = stream.read(limits[suffix] + 1)
    require(len(raw) <= limits[suffix], "invalid_source")
    return suffix, raw


def intake(brief, site=None):
    """Shared path-based entry. Keep native Office/CAD files local to this adapter."""
    suffix, raw = _read(brief, {".md": 200_000, ".txt": 200_000, ".docx": 32_000_000, ".pdf": 32_000_000})
    if suffix in (".docx", ".pdf"):
        if suffix == ".pdf":
            from .pdf_source import transcription
        else:
            from .docx_source import transcription
        raw = transcription(raw)
        require(len(raw) <= 200_000, "invalid_source")
    project = dict(commission=raw.decode("utf-8"), source_sha256=sha256(raw).hexdigest())
    if site:
        suffix, drawing = _read(site, {".json": 200_000, ".dxf": 16_000_000})
        if suffix == ".dxf":
            from .dxf_source import site_from_dxf
            project["layout_site"] = site_from_dxf(drawing)
        else:
            project["layout_site"] = decode(drawing)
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
