"""Retrieve public case pages and keep only individually selected design references."""

from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import re
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener
from xml.etree import ElementTree

from integrations.ai import NoRedirect
from domain.inputs import DesignError


DOMAINS = ("gooood.cn", "archina.com", "archdaily.cn", "archdaily.com", "hao.shejidaren.com")
# Curated source excerpts, paraphrased from architects' project descriptions. Kept for offline use.
CATALOG = (
    ("江阴市新中医院", "https://www.gooood.cn/jiangyin-new-chinese-medicine-hospital-by-jiangsu-provincial-zhongrui-east-china-design.htm",
     "十字医疗街连接急诊、门诊、医技与住院部门。"),
    ("绥化市第一人民医院", "https://www.archina.com/index.php?a=show&g=works&id=160002&m=index",
     "问询与休息等公共服务沿医疗街集中布置，方便门诊与医技共用。"),
    ("深圳市人民医院龙华分院", "https://www.archdaily.cn/cn/1038605/shen-zhen-shi-ren-min-yi-yuan-long-hua-fen-yuan-perkins-and-will",
     "候诊和诊疗从前区进入，医护使用后区通道，门急诊共享医技。"),
    ("深圳市中医院光明院区", "https://www.archdaily.cn/cn/1015388/shen-zhen-shi-zhong-yi-yuan-guang-ming-yuan-qu-meng-jian-min-tuan-dui",
     "在住院街下设置车辆落客接驳，衔接门诊、急诊与住院人流。"),
    ("宁波市杭州湾医院", "https://www.archdaily.cn/cn/940220/zhu-bo-shi-hang-zhou-wan-yi-yuan-shen-zong-yuan-ben-yuan-yi-liao-jian-zhu-she-ji-yan-jiu-yuan",
     "医技位于院区中央，医疗主街串起门诊与医技模块。"),
)


def allowed(url):
    p = urlsplit(url)
    return p.scheme == "https" and not p.username and not p.password and p.port in (443, None) and any(
        p.hostname == d or p.hostname == "www." + d for d in DOMAINS)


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

    def handle_starttag(self, tag, attrs):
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
                self.title = text.split("|")[0].strip()
            else:
                self.body.extend(re.split(r"[。！？]", text))
            self.active = None


def read_case(url):
    if not allowed(url):
        raise DesignError("请选择约定的案例网站上的 HTTPS 项目页。")
    parsed = Paragraphs()
    parsed.feed(fetch(url).decode("utf-8", "replace"))
    lines = [s.strip() for s in parsed.body if 16 <= len(s.strip()) <= 140 and
             re.search("门诊|急诊|医技|医疗街|儿科", s) and re.search("相邻|布置|组织|联系|交通|连接|流线|分区|串联", s)]
    if not parsed.title or not lines:
        raise DesignError("项目页没有可核对的平面做法。")
    scale = next((s.strip() for s in parsed.body if len(s.strip()) <= 150 and
                  re.search(r"床位.{0,8}\d|\d+\s*(?:张床位|床)|建筑面积.{0,12}\d", s)), None)
    return dict(name=parsed.title, url=url, highlight=lines[0], source="project_page",
                **({"scale_evidence": scale} if scale else {}))


def recommend_cases(project, supplied=(), *, progress=None):
    if isinstance(supplied, str) or not isinstance(supplied, (tuple, list)) or len(supplied) > 5:
        raise DesignError("最多提供五个案例项目页。")
    candidates = []
    gaps = []
    if progress:
        progress("查找来源")
    if supplied:
        urls = supplied
    else:
        region = project.get("location") or ""
        query = " OR ".join("site:" + d for d in DOMAINS)
        # Search contains public architectural terms only, never names, brief text or coordinates.
        kind = project.get("hospital_type")
        hospital = kind if kind in ("综合医院", "儿童医院", "专科医院", "中医院", "门诊部") else "医院"
        scale = re.search(r"\d{1,7}(?:\.\d+)?\s*(?:张床位|床|平方米|㎡|人次)", str(project.get("scale") or ""))
        capacity = scale[0] if scale else f"{project['beds']}床" if type(project.get("beds")) is int else ""
        q = f"({query}) {hospital} 门诊 平面 {region} {capacity}".strip()
        try:
            rss = ElementTree.fromstring(fetch("https://www.bing.com/search?" + urlencode({"format":"rss", "q":q})))
            urls = [n.text for n in rss.findall(".//item/link") if n.text and allowed(n.text)][:5]
        except (OSError, ValueError, ElementTree.ParseError):
            urls = []
    def show_sources(batch):
        if progress and batch:
            progress("核对项目页")
            for url in batch:
                try:
                    if allowed(url):
                        progress(urlsplit(url).hostname.removeprefix("www."))
                except ValueError:
                    continue
    def read(url):
        try:
            return read_case(url)
        except (OSError, ValueError):
            return None
    with ThreadPoolExecutor(max_workers=3) as pool:
        show_sources(urls)
        for url, row in zip(urls, pool.map(read, urls)):
            if row:
                candidates.append(row)
            elif supplied:
                gaps.append("无法核对提供的案例项目页：" + url)
        if not supplied and len(candidates) < 5:
            known = [url for _, url, _ in CATALOG if url not in urls]
            show_sources(known)
            for row in pool.map(read, known):
                if row:
                    candidates.append(row)
    if not supplied:
        if progress:
            progress("整理案例")
        if not candidates:
            gaps.append("本次未取得可核对的在线项目页，以下可用条目来自已整理案例库。")
        candidates.extend(dict(name=name, url=url, highlight=note, source="reviewed_catalog") for name, url, note in CATALOG)
    result = []
    seen = set()
    for row in candidates:
        url = row["url"]
        if url in seen:
            continue
        seen.add(url)
        result.append(dict(id=f"case-{len(result)+1}", **row))
        if len(result) == 5:
            break
    return dict(options=result, selected=[], gaps=gaps, status="offered")
