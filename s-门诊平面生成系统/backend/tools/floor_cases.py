"""Retrieve public case pages and keep only individually selected design references."""

from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from itertools import cycle, zip_longest
import re
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, build_opener

from domain.floor_draft import fingerprint
from domain.inputs import DesignError
from integrations.ai import NoRedirect
from integrations.web_search import search_config, search_urls


DOMAINS = ("gooood.cn", "archina.com", "archdaily.cn", "archdaily.com", "hao.shejidaren.com")
IMAGE_HOSTS = {"oss.gooood.cn", "images.adsttc.com", "www.archina.com", "archina.com", "hao.shejidaren.com"}


def allowed(url):
    if not isinstance(url, str):
        return False
    try:
        p = urlsplit(url)
        return p.scheme == "https" and not p.username and not p.password and p.port in (443, None) and any(
            p.hostname == d or p.hostname == "www." + d for d in DOMAINS)
    except ValueError:
        return False


def fetch(url):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; OutpatientDesign/1.0)"})
    with build_opener(NoRedirect()).open(request, timeout=6) as response:
        return response.read(2 * 1024 * 1024)


class Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = None
        self.body = []
        self.title = ""
        self.image = None
        self.page_title = None

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            meta = dict(attrs)
            key = meta.get("property") or meta.get("name")
            if key == "og:title" and self.page_title is None:
                self.page_title = meta.get("content")
            if key in {"og:image", "twitter:image"} and self.image is None:
                self.image = meta.get("content")
        if tag in ("p", "title"):
            self.active = tag
            self.parts = []

    def handle_data(self, data):
        if self.active:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if self.active == tag:
            text = "".join(self.parts).strip()
            if tag == "title":
                if not self.title:
                    self.title = text.split("|")[0].strip()
            else:
                self.body.extend(re.split(r"[。！？]", text))
            self.active = None


def read_case(url):
    page = url
    for _ in range(4):
        if not allowed(page):
            raise DesignError("请选择约定的案例网站上的 HTTPS 项目页。")
        try:
            body = fetch(page)
            break
        except HTTPError as error:
            location = error.headers.get("Location")
            if error.code not in (301, 302, 303, 307, 308) or not location:
                raise
            error.close()
            page = urljoin(page, location)
    else:
        raise DesignError("案例项目页跳转过多。")
    parsed = Paragraphs()
    parsed.feed(body.decode("utf-8", "replace"))
    name = (parsed.page_title or parsed.title).split("|")[0].strip()
    lines = [s.strip() for s in parsed.body if 16 <= len(s.strip()) <= 200 and
             re.search("门诊|急诊|医技|医疗街|儿科|诊疗|候诊|医院", s) and
             re.search("相邻|布置|组织|联系|交通|连接|流线|分区|串联|落位|布局|空间|入口|走廊|功能涵盖", s)]
    if not name or not lines:
        raise DesignError("项目页没有可核对的平面做法。")
    highlight = max(lines, key=lambda line: len(re.findall("门诊|候诊|流线|医技|入口", line)))
    scale = next((s.strip() for s in parsed.body if len(s.strip()) <= 150 and
                  re.search(r"床位.{0,8}\d|\d+\s*(?:张床位|床)|(?:建筑|首层|一层)面积.{0,12}\d", s)), None)
    row = dict(name=name, url=page, evidence_id=fingerprint(page), highlight=highlight, source="project_page")
    floor_size = next((s.strip() for s in parsed.body if len(s.strip()) <= 150 and
                       re.search(r"(首层|一层|底层)(建筑)?(面积|建面).{0,8}\d", s)), None)
    if scale or floor_size:
        row["scale_evidence"] = "。".join(dict.fromkeys(s for s in (floor_size, scale) if s))
    if parsed.image:
        image = urljoin(page, parsed.image)
        try:
            uri = urlsplit(image)
            if uri.scheme == "https" and uri.hostname in IMAGE_HOSTS and uri.port in (None, 443) and not uri.username and not uri.password:
                row["image_url"] = image
        except ValueError:
            pass  # An unusable preview does not invalidate the project evidence.
    return row


def capacity_term(project):
    scale = re.search(r"\d{1,7}(?:\.\d+)?\s*(?:张床位|张床|床位|床|平方米|㎡|人次)", str(project.get("scale") or ""))
    return scale[0] if scale else f"{project['beds']}床" if type(project.get("beds")) is int else ""


def discover_urls(project, queries, pool):
    try:
        config = search_config()
    except DesignError as exc:
        return [], [str(exc)], True

    kind = project.get("hospital_type")
    hospital = kind if kind in ("综合医院", "儿童医院", "专科医院", "中医院", "门诊部") else "医院"
    region = str(project.get("location") or "")
    if not re.fullmatch(r"[\u4e00-\u9fff]{2,8}市?", region):
        region = ""
    capacity = capacity_term(project)

    def search(job):
        term, site = job
        query = " ".join(part for part in (hospital, term, region, capacity) if part)
        try:
            return [url for url in search_urls(config, query, site) if allowed(url)], None
        except DesignError as exc:
            return [], str(exc)

    # SearchPro accepts one site per request. Rotate the focus across the source list.
    batches = list(pool.map(search, zip(cycle(queries or ("门诊 平面",)), DOMAINS)))
    errors = [error for _, error in batches if error]
    gaps = ["部分网页搜索请求失败。"] if 0 < len(errors) < len(batches) else []
    gaps.extend(dict.fromkeys(errors))
    ranked = zip_longest(*(urls for urls, _ in batches if urls))
    urls = list(dict.fromkeys(url for rank in ranked for url in rank if url))[:12]
    return urls, gaps, len(errors) == len(batches)


def recommend_cases(project, supplied=(), *, queries=(), progress=None, on_case=None):
    if not isinstance(supplied, (tuple, list)) or len(supplied) > 5:
        raise DesignError("最多提供五个案例项目页。")
    if any(not isinstance(url, str) for url in supplied):
        raise DesignError("案例项目页地址应为网址文本。")
    result = []
    seen = set()
    gaps = []

    limit = 12 if project.get("site") else 5

    def retain(row):
        if not row or len(result) >= limit or row["url"] in seen:
            return
        seen.add(row["url"])
        case = dict(id=f"case-{len(result)+1}", **row)
        result.append(case)
        if on_case:
            on_case(case)

    def read(url):
        try:
            return read_case(url)
        except (OSError, ValueError):
            return None

    failed = False
    with ThreadPoolExecutor(max_workers=3) as pool:
        urls = supplied
        if not supplied:
            if progress:
                progress("搜索网页案例")
            urls, gaps, failed = discover_urls(project, queries, pool)
        if progress and urls:
            progress("核对项目页")
            for host in dict.fromkeys(urlsplit(url).hostname for url in urls if allowed(url)):
                progress(host.removeprefix("www."))
        for url, row in zip(urls, pool.map(read, urls)):
            if row:
                retain(row)
            elif supplied:
                gaps.append("无法核对提供的案例项目页：" + url)
    if not supplied and len(result) < 5 and (urls or not gaps):
        gaps.append(f"本轮核对了 {len(result)} 个在线项目页。" if result else "本轮未找到可核对的建筑案例项目页。")
    return dict(options=result, selected=[], gaps=gaps, status="offered" if result else "search_failed" if failed else "empty")
