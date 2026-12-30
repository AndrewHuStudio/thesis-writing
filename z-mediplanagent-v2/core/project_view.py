"""Bind the exact reviewed model view to the unchanged local source and metric survey."""
from hashlib import sha256
import re
import unicodedata

from shared.spatial.site import check_boundaries
from .data import fingerprint, require
from .diagnostics import RestrictedArgument
from .supplements import original, validate_history

PRIVATE = re.compile(
    r"[\x00-\x08\x0b-\x1f\\@{}]|https?:|file:|www\.|://|[A-Za-z]:/|(?:^|\s)/\w|"
    r"\.(?:dwg|dxf|3dm|pdf|sqlite|db|json|env|png|jpg)\b|"
    r"langsmith|traceback|stacktrace|bearer|password|secret|token|api[_ -]?key|cookie|"
    r"latitude|longitude|GPS|定位(?!置)|地理位置|位置(?:坐标|分享|链接|信息)|经纬度?|经度|纬度|坐标系|"
    r"地址|街道|(?:路|街|巷|弄|道|里|段|胡同)\s*[甲乙丙丁]?\s*\d+\s*(?:号|弄|栋)|省.{0,12}市|市.{0,12}区|"
    r"身份证|住址|病历号|手机号?|联系方式|联系人|姓名|电话|邮箱|患者名|微信|"
    r"(?:\d[\s-]*){7}|[+-]?\d+\.\d{4,}\s*[,，]\s*[+-]?\d+\.\d{4,}|"
    r"\[\s*[-\d.]+\s*[,，]\s*[-\d.]+|[a-z0-9+/]{80,}", re.I)


def allow(condition):
    require(condition, "disclosure_denied")


def exact(obj, fields):
    allow(type(obj) is dict and obj.keys() == set(fields.split()))


def subset(obj, fields):
    allow(type(obj) is dict and obj.keys() <= set(fields.split()))


def text_issue(value):
    if type(value) is not str or not value.strip():
        return "blank"
    if len(value) > 8000:
        return "length"
    normalized = unicodedata.normalize("NFKC", value)
    if PRIVATE.search(normalized) or any(unicodedata.category(c) == "Cf" for c in value):
        return "restricted"
    return None


def text(value):
    allow(text_issue(value) is None)


def clean_strings(value, *, field=None):
    if type(value) is str:
        issue = text_issue(value)
        if issue and field:
            raise RestrictedArgument(field, issue)
        allow(issue is None)
    elif type(value) is list:
        for item in value:
            clean_strings(item, field=field + "[]" if field else None)
    elif type(value) is dict:
        for key, item in value.items():
            clean_strings(item, field=f"{field}.{key}" if field else None)


def coordinates(pair):
    allow(type(pair) is list and len(pair) == 2
          and all(type(v) in (int, float) and abs(v) < 10000 for v in pair))


# Region and published standard identifiers may occur several times in a brief.
# Replace only these typed references. The ordinary privacy gate still checks
# the entire result, including contact details, file paths and free text.
_REGION = re.compile(
    r"(?:^|[。；，、\n\t]|位于|选址于|在)(?:[一-龥]{0,8}?(?:位于|选址于|在))?"
    r"([一-龥]{2,4}?省)?([一-龥]{2,7}?市)([一-龥]{1,6}?[区县])")
_STANDARD = re.compile(r"(?<![a-zA-Z])((?:GB|JGJ|SJG|DB|建标)(?:/T)?)[ \t]*[0-9]{3,6}[-–—][0-9]{4}(?![0-9])")


def review_text(value, *, initial=""):
    regions = _REGION.findall(initial) + _REGION.findall(value)
    for province, city, district in regions:
        if province:
            text(province)
        text(city)
        text(district)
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
    return value


def commissioning(project, *, survey=False):
    if "supplements" in project:
        items = project["supplements"]
        validate_history(items)
        visible = [row | {"text": row["text"].replace("\r\n", "\n")} for row in items]
        if survey:
            visible = [row | {"text": review_text(row["text"], initial=project["commission"])} for row in visible]
        clean_strings(visible)
        return commissioning(original(project), survey=survey) | {"supplements": visible}
    if "source_sha256" in project:
        exact(project, "commission source_sha256" + (" layout_site" if "layout_site" in project else ""))
        allow(project["source_sha256"] == sha256(project["commission"].encode()).hexdigest())
        # Preserve raw file identity locally. Only canonical text enters the existing privacy gate.
        project = project | {"commission": project["commission"].replace("\r\n", "\n")}
        if survey:
            project["commission"] = review_text(project["commission"])
        text(project["commission"])
        if "layout_site" not in project:
            return project
    else:
        exact(project, "commission layout_site")
    text(project["commission"])
    site = project["layout_site"]
    exact(site, "units redline buildable entrances")
    allow(site["units"] == "m")
    for ring in (site["redline"], site["buildable"]):
        if survey:
            allow(type(ring) is list and 4 <= len(ring) <= 257)
        else:
            require(type(ring) is list and len(ring) == 7, "seven_points_required")
        for point in ring:
            coordinates(point)
        require(ring[-1] == ring[0], "closure_required")
    check_boundaries(site)
    for entry in site["entrances"]:
        coordinates(entry["point"])
        text(entry["id"])
        text(entry["role"])
    return project


def verified_view(project, digest):
    if digest is None:
        return commissioning(project)
    allow("source_sha256" in project)
    visible = commissioning(project, survey=True)
    allow(fingerprint(original(visible)) == digest)
    return visible
