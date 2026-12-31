"""Preserve the original project for identity, publication and geometry."""

from hashlib import sha256
from os.path import abspath
from pathlib import Path
import re
import unicodedata

from graph.state import ROLES
from infrastructure.data import Denied, decode, fingerprint, require
from services.documents.requirements import bind
from services.geometry.site import check_boundaries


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


PRIVATE = re.compile(
    r"[\x00-\x08\x0b-\x1f\\@{}]|https?:|file:|www\.|://|[A-Za-z]:/|(?:^|\s)/\w|"
    r"\.(?:dwg|dxf|3dm|pdf|sqlite|db|json|env|png|jpg)\b|"
    r"langsmith|traceback|stacktrace|bearer|password|secret|token|api[_ -]?key|cookie|"
    r"latitude|longitude|GPS|定位(?!置)|地理位置|位置(?:坐标|分享|链接|信息)|经纬度?|经度|纬度|坐标系|"
    r"地址|街道|(?:路|街|巷|弄|道|里|段|胡同)\s*[甲乙丙丁]?\s*\d+\s*(?:号|弄|栋)|省.{0,12}市|市.{0,12}区|"
    r"身份证|住址|病历号|手机号?|联系方式|联系人|姓名|电话|邮箱|患者名|微信|"
    r"(?:\d[\s-]*){7}|[+-]?\d+\.\d{4,}\s*[,，]\s*[+-]?\d+\.\d{4,}|"
    r"\[\s*[-\d.]+\s*[,，]\s*[-\d.]+|[a-z0-9+/]{80,}", re.I)


def _text(value):
    normalized = unicodedata.normalize("NFKC", value)
    require(0 < len(value) <= 8000 and not PRIVATE.search(normalized)
            and not any(unicodedata.category(c) == "Cf" for c in value), "disclosure_denied")


# Region and published standard identifiers may occur several times in a brief.
# Replace only these typed references. The ordinary privacy gate still checks
# the entire result, including contact details, file paths and free text.
_REGION = re.compile(
    r"(?:^|[。；，、\n\t]|位于|选址于|在)(?:[一-龥]{0,8}?(?:位于|选址于|在))?"
    r"([一-龥]{2,4}?省)?([一-龥]{2,7}?市)([一-龥]{1,6}?[区县])")
_STANDARD = re.compile(r"(?<![a-zA-Z])((?:GB|JGJ|SJG|DB|建标)(?:/T)?)[ \t]*[0-9]{3,6}[-–—][0-9]{4}(?![0-9])")


def review_text(value):
    """Use the same text gate for a new commission and a later user reply."""
    require(type(value) is str and value.strip() and len(value) <= 8000, "disclosure_denied")
    value = value.replace("\r\n", "\n")
    regions = _REGION.findall(value)
    for province, city, district in regions:
        if province:
            _text(province)
        _text(city)
        _text(district)
        if province:
            value = value.replace(province + city + district, "项目所在地")
            value = value.replace(province + city, "当地").replace(province, "当地")
        value = value.replace(city + district, "项目所在地")
        value = value.replace(city, "当地").replace(district, "当地")
        # Only a geographical subject, not a matching fragment in a room name.
        value = re.sub(r"(^|[。；，、\n\t])" + re.escape(city[:-1]) + r"(?=是|属于|位于|地处)", r"\1当地", value)
    value = _STANDARD.sub(r"\1〔编号留存本地〕", value)
    # A road class and a campus label in separate cells are not a city/district pair.
    value = re.sub(r"城市(?=(?:主干路|次干路|支路)\t[^\n]{0,10}区)", "", value)
    _text(value)
    return value


def commissioning(project):
    """Return the reviewed brief and local survey. Preserve the original file digest."""
    project = parse({"project": project})
    text = review_text(project["commission"])
    site = project.get("layout_site")
    if site:
        for points in (site["redline"], site["buildable"]):
            require(points[-1] == points[0], "closure_required")
            require(all(abs(n) < 10000 for point in points for n in point), "disclosure_denied")
        for entry in site["entrances"]:
            _text(entry["id"])
            _text(entry["role"])
            require(all(abs(n) < 10000 for n in entry["point"]), "disclosure_denied")
        require(all(n < 10000 for n in site.get("column_grid", {}).values()), "disclosure_denied")
    return project | {"commission": text}


def check(payload):
    """Inspect locally. Neither the original brief nor model-ready input leaves this function."""
    project = parse(payload)
    site = project.get("layout_site")
    contract = bind(project, 1)
    summary = dict(hard=len(contract["hard"]), unresolved=len(contract["unresolved"]),
                   conflicts=len(contract.get("conflicts", ())))
    report = dict(status="offline_checked", authorized=False, attempts=0,
                  project=fingerprint(payload), source_sha256=project.get("source_sha256"),
                  site_status="supplied" if site else "required_for_geometry",
                  requirements=summary | {"digest": fingerprint(contract)}, roles=[])
    try:
        commissioning(project)
    except Denied as error:
        return report | {"reason": str(error)}
    report["roles"] = [name.title() for name in ROLES if site or name in ("lead", "analyst")]
    return report
