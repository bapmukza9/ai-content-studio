"""검색 트렌드, 뉴스, 커뮤니티에서 최근 이슈를 수집"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit, parse_qsl
from urllib.request import Request, urlopen
from urllib.robotparser import RobotFileParser

import engine
import keyword_search
import news_screening
import blog_performance

SOURCES = [
    {"id": "google", "name": "Google Trends", "kind": "search", "url": engine.TRENDS_URL},
    {"id": "signal", "name": "시그널 검색어", "kind": "search", "url": "https://signal.bz/", "endpoint": "https://api.signal.bz/news/realtime"},
    {"id": "newsis", "name": "뉴시스 최신 뉴스", "kind": "news", "url": "https://www.newsis.com/realnews/"},
    {"id": "yna", "name": "연합뉴스 최신 뉴스", "kind": "news", "url": "https://www.yna.co.kr/news"},
    {"id": "blog_interest", "name": "내 블로그 관심 주제 · 언론사 뉴스", "kind": "news", "url": "https://blog.naver.com/your_blog_id"},
    {"id": "dcinside", "name": "디시 실시간 베스트", "kind": "community", "url": "https://gall.dcinside.com/board/lists/?id=dcbest"},
    {"id": "geeknews", "name": "GeekNews", "kind": "community", "url": "https://news.hada.io/new"},
    {"id": "ruliweb", "name": "루리웹 실시간 베스트", "kind": "community", "url": "https://m.ruliweb.com/best/"},
    {"id": "theqoo", "name": "더쿠 HOT", "kind": "community", "url": "https://theqoo.net/hot"},
    {"id": "naver_news", "name": "네이버 뉴스 API", "kind": "news", "url": "https://developers.naver.com/docs/serviceapi/search/news/news.md"},
]
# 언론사 RSS는 원문 교차 확인과 직접 검색에 사용

# Checked 2026-10-13: feed and article paths allowed by robots.txt
# disallowed), 머니투데이·이데일리 (robots.txt unreachable, so fail closed), 한겨레 (RSS items carry no

PRESS_FEEDS = [
    {"id": "rss_yna", "name": "연합뉴스", "kind": "news", "url": "https://www.yna.co.kr/rss/news.xml"},
    {"id": "rss_khan", "name": "경향신문", "kind": "news", "url": "https://www.khan.co.kr/rss/rssdata/total_news.xml"},
    {"id": "rss_donga", "name": "동아일보", "kind": "news", "url": "https://rss.donga.com/total.xml"},
    {"id": "rss_chosun", "name": "조선일보", "kind": "news", "url": "https://www.chosun.com/arc/outboundfeeds/rss/?outputType=xml"},
    {"id": "rss_hankyung", "name": "한국경제", "kind": "news", "url": "https://www.hankyung.com/feed/all-news"},
    {"id": "rss_mk", "name": "매일경제", "kind": "news", "url": "https://www.mk.co.kr/rss/30000001/"},
    {"id": "rss_sedaily", "name": "서울경제", "kind": "news", "url": "https://www.sedaily.com/rss/newsall"},
    {"id": "rss_sbs", "name": "SBS 뉴스", "kind": "news", "url": "https://news.sbs.co.kr/news/newsflashRssFeed.do?plink=RSSREADER"},
]
PERIOD = 300
LOCK = threading.RLock()
COLLECT_LOCK = threading.Lock()
STOP = threading.Event()
THREAD = None
USER_AGENT = "ContentStudioResearch/1.0 (local graduation project)"
_ROBOTS = {}


class Node:
    def __init__(self, tag="root", attrs=None, parent=None):
        self.tag, self.attrs, self.parent = tag, dict(attrs or []), parent
        self.children = []

    def all(self, tag=None, cls=None):
        out = []
        for child in self.children:
            if isinstance(child, Node):
                if (tag is None or child.tag == tag) and (cls is None or cls in child.attrs.get("class", "").split()):
                    out.append(child)
                out.extend(child.all(tag, cls))
        return out

    def text(self):
        if self.tag in {"script", "style"}:
            return ""
        return engine.clean(" ".join(c.text() if isinstance(c, Node) else c for c in self.children))

    def first(self, tag=None, cls=None):
        found = self.all(tag, cls)
        return found[0] if found else Node()


class Tree(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.root = Node()
        self.stack = [self.root]
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in self.VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def number(text):
    match = re.search(r"\d[\d,]*", str(text))
    return int(match[0].replace(",", "")) if match else None


def moment(value):
    try:
        date = datetime.fromisoformat(value)
        return date.astimezone(engine.KST) if date.tzinfo else date.replace(tzinfo=engine.KST)
    except (TypeError, ValueError):
        return None


def canonical(url):
    parsed = urlsplit(engine.safe_url(url))

    ignored = {"mid", "page", "t", "_dcbest", "go", "utm_source", "utm_medium", "utm_campaign"}
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parsed.query) if k not in ignored))
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, query, ""))


def topic(title):
    text = re.sub(r"^\s*(?:\[[^\]]{1,18}\]\s*)+", "", engine.clean(title))
    text = re.sub(r"(?i)\s*\.(?:jpg|gif|png|txt|mp4)\s*$", "", text)
    text = re.sub(r"^(?:싱글벙글|오늘자|현시각|현재|요즘)\s+", "", text)
    for pattern in [r"미스터트롯\s*\d*", r"아이폰\s*\d+(?:\s*(?:프로|맥스|에어))?", r"전국노래자랑", r"(?:ChatGPT|챗GPT|챗지피티)"]:
        match = re.search(pattern, text, re.I)
        if match:
            # 같은 인물의 다른 소식이 합쳐지지 않게 사건 표현은 보관
            return text[:60], match[0]
    words = text.split()
    return text[:60], " ".join(words[:3])[:60]


def observation(source_id, title, url, published=None, rank=None, metrics=None, publisher="", keyword=None):
    title = engine.clean(title)[:180]
    cleaned, query = topic(title)
    if not cleaned or len(cleaned) < 2:
        return None
    address = canonical(url)
    return {"id": hashlib.sha256((source_id + address).encode()).hexdigest()[:24],
            "source_id": source_id, "title": title, "keyword": keyword or cleaned,
            "query": query or cleaned, "url": address, "published": published,
            "rank": rank, "metrics": {k: v for k, v in (metrics or {}).items() if v is not None},
            "publisher": publisher}


def list_time(value, now):
    """목록에 표시된 시각을 읽기"""
    value = value.strip()
    full = re.search(r"(\d{4})[.-](\d{2})[.-](\d{2})\s+(\d{2}):(\d{2})(?::(\d{2}))?", value)
    if full:
        try:
            return datetime(*[int(x or 0) for x in full.groups()], tzinfo=engine.KST)
        except ValueError:
            return None
    short = re.fullmatch(r"(\d{2})-(\d{2})\s+(\d{2}):(\d{2})", value)
    if short:
        try:
            date = datetime(now.year, *map(int, short.groups()), tzinfo=engine.KST)
            if date > now + timedelta(days=1):
                date = date.replace(year=now.year-1)
            return date
        except ValueError:
            return None
    if re.fullmatch(r"\d{2}:\d{2}", value):
        try:
            hour, minute = map(int, value.split(":"))
            return now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        except ValueError:
            return None
    return None


def parse_signal(text, now):
    data = json.loads(text)

    provider_time = datetime.fromtimestamp(float(data["now"])/1000, engine.KST)
    if not -120 <= (now-provider_time).total_seconds() <= PERIOD*3:
        raise engine.PipelineError("검색어 제공 시각이 오래되어 최신 후보로 사용하지 않습니다.")
    rows = []
    for item in data.get("top10", [])[:10]:
        keyword = engine.clean(item.get("keyword", ""))
        rank = item.get("rank")
        if not 2 <= len(keyword) <= 80 or type(rank) is not int or not 1 <= rank <= 10:
            continue

        row = observation("signal", keyword, "https://signal.bz/", rank=rank, keyword=keyword)
        if not row:
            continue
        row["id"] = hashlib.sha256(("signal"+keyword.casefold()).encode()).hexdigest()[:24]
        row.update(provider_reported_at=provider_time.isoformat())
        rows.append(row)
    return rows


def parse_page(source_id, text, now=None):
    now = now or datetime.now(engine.KST)
    tree = Tree(text).root
    rows = []
    if source_id == "newsis":
        for row in tree.first("ul", "articleList2").all("li"):
            title = row.first("p", "tit").text()
            anchor = next((a for a in row.all("a") if "/view/NISX" in a.attrs.get("href", "")), None)
            stamp = list_time(row.first("p", "time").text(), now)
            if title and anchor:
                rows.append(observation(source_id, title, urljoin("https://www.newsis.com", anchor.attrs["href"]), stamp.isoformat() if stamp else None, publisher="뉴시스"))
    elif source_id == "yna":
        for row in tree.first("div", "list-type212").all("li"):
            anchor = row.first("a", "tit-news")
            stamp = list_time(row.first("span", "txt-time").text(), now)
            if "/view/AKR" in anchor.attrs.get("href", ""):
                rows.append(observation(source_id, anchor.text(), urljoin("https://www.yna.co.kr", anchor.attrs["href"]), stamp.isoformat() if stamp else None, publisher="연합뉴스"))
    elif source_id == "ruliweb":
        for row in tree.all("tr", "table_body"):
            anchor = row.first("a", "subject_link")
            if "/read/" not in anchor.attrs.get("href", ""):
                continue
            stamp = list_time(row.first("span", "time").text(), now)

            title = " ".join(c.text() if isinstance(c, Node) else c for c in anchor.children if not isinstance(c, Node) or "replycount" not in c.attrs.get("class", "").split())
            rows.append(observation(source_id, title, anchor.attrs["href"], stamp.isoformat() if stamp else None,
                                    metrics={"views":number(row.first("span", "hit").text()),"votes":number(row.first("span", "recomd").text()),"comments":number(row.first("span", "replycount").text())}))
    elif source_id == "theqoo":
        for row in tree.all("tr"):
            if not re.fullmatch(r"\d+", row.first("td", "no").text().strip()):
                continue
            anchor = row.first("td", "title").first("a")
            if not re.fullmatch(r"/hot/\d+", anchor.attrs.get("href", "")):
                continue
            stamp = list_time(row.first("td", "time").text(), now)
            rows.append(observation(source_id, anchor.text(), urljoin("https://theqoo.net", anchor.attrs["href"]), stamp.isoformat() if stamp else None,
                                    metrics={"views":number(row.first("td", "m_no").text()),"comments":number(row.first("a", "replyNum").text())}))
    elif source_id == "dcinside":
        for row in tree.all("tr", "ub-content"):
            if not row.attrs.get("data-no") or row.attrs.get("data-type") == "icon_notice":
                continue
            title_node = row.first("td", "gall_tit")
            anchors = [a for a in title_node.all("a") if "/board/view/" in a.attrs.get("href", "") and "reply_numbox" not in a.attrs.get("class", "")]
            if not anchors:
                continue
            published = moment(row.first("td", "gall_date").attrs.get("title"))
            rows.append(observation(source_id, anchors[0].text(), urljoin("https://gall.dcinside.com", anchors[0].attrs["href"]),
                                    published.isoformat() if published else None,
                                    metrics={"views": number(row.first("td", "gall_count").text()),
                                             "votes": number(row.first("td", "gall_recommend").text()),
                                             "comments": number(row.first("span", "reply_num").text())}))
    elif source_id == "geeknews":
        for row in tree.all("div", "topic_row"):
            title_node = row.first("div", "topictitle").first("a")

            titles = [a for a in row.first("div", "topictitle").all("a") if a.text()]
            info = row.first("div", "topicinfo")
            comment = next((a for a in info.all("a") if "data-topic-comment-count" in a.attrs), Node())
            stamp = moment(row.first("time").attrs.get("datetime"))
            identity = row.attrs.get("data-topic-state-id")
            if not titles or not identity:
                continue
            rows.append(observation(source_id, titles[0].text(), "https://news.hada.io/topic?id=" + identity,
                                    stamp.isoformat() if stamp else None, None,
                                    {"votes": number(info.first("span").text()), "comments": number(comment.attrs.get("data-topic-comment-count", ""))}))
    seen = set()
    result = []
    for row in rows:
        if row and row["id"] not in seen:
            seen.add(row["id"])
            result.append(row)
    return result[:60]


def fetch(url, headers=None):

    with urlopen(Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})}), timeout=10) as response:
        raw = response.read(2_500_001)
        if len(raw) > 2_500_000:
            raise engine.PipelineError("응답 크기 제한 초과")
        charset = response.headers.get_content_charset()
    if not charset:
        match = re.search(br"charset\s*=\s*[\"']?([a-zA-Z0-9_-]+)", raw[:8000])
        charset = match[1].decode() if match else "utf-8"
    return raw.decode(charset, "replace")


DC_DATE = "{http://purl.org/dc/elements/1.1/}date"


def parse_rss(source, text, now):
    """언론사 피드에서 원문 주소와 발행 시각을 가져온다"""
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", text))
    except ET.ParseError:
        return []
    rows = []
    for item in root.findall("./channel/item")[:150]:
        title, link = engine.clean(item.findtext("title", "")), (item.findtext("link") or "").strip()
        stamp = None
        for value, parse in ((item.findtext("pubDate"), parsedate_to_datetime), (item.findtext(DC_DATE), datetime.fromisoformat)):
            try:
                stamp = parse(value.strip())
                break
            except (AttributeError, TypeError, ValueError, IndexError):
                continue
        if not title or not link or not stamp:
            continue
        stamp = (stamp if stamp.tzinfo else stamp.replace(tzinfo=engine.KST)).astimezone(engine.KST)
        if not -900 <= (now - stamp).total_seconds() <= 172800:
            continue
        try:
            engine.safe_url(link)
        except engine.PipelineError:
            continue
        row = observation(source["id"], title, link, stamp.isoformat(), publisher=source["name"])
        if row:
            rows.append(row)
    return rows


def collect_press(source, now):
    cached = latest(source["id"])
    if cached and 0 <= (now - cached[0]).total_seconds() < PERIOD:
        return
    rows, state = [], {"state": "ok", "note": "언론사 RSS 원문 주소 수집"}
    try:
        if not allowed(source["url"]):
            state = {"state": "restricted", "note": "사이트 수집 규칙에 따라 자동 조회 제외"}
        else:
            rows = parse_rss(source, fetch(source["url"]), now)
            if not rows:
                state = {"state": "unavailable", "note": "RSS 목록을 확인하지 못했습니다."}
    except Exception:
        state = {"state": "error", "note": "일시적으로 수집하지 못했습니다."}
    store(source["id"], rows, state, now)


def press_stories(keyword, window_minutes=1440, now=None):
    """모아 둔 기사 제목에서 키워드를 검색"""
    keyword_search.validate_window(window_minutes)
    now = now or datetime.now(engine.KST)
    stories = []
    for source in PRESS_FEEDS + [s for s in SOURCES if s["id"] in {"newsis", "yna"}]:
        cached = latest(source["id"])
        if not cached or cached[2].get("state") != "ok" or (now - cached[0]).total_seconds() > PERIOD * 3:
            continue
        for item in cached[1]:
            stamp = moment(item.get("published"))
            if stamp and 0 <= (now - stamp).total_seconds() <= window_minutes * 60 and keyword_search.title_matches(item["title"], keyword):
                stories.append({"title": item["title"], "url": item["url"], "published": item["published"],
                                "publisher": item.get("publisher") or source["name"], "type": "news_headline"})
    return sorted({s["url"]: s for s in stories}.values(), key=lambda s: s["published"], reverse=True)[:12]


def allowed(url):
    parsed = urlsplit(url)
    host = parsed.netloc
    cache = _ROBOTS.get(host)
    if cache and time.monotonic() - cache[0] < 3600:
        return cache[1].can_fetch(USER_AGENT, url)
    try:
        text = fetch(f"{parsed.scheme}://{host}/robots.txt")
        if "<html" in text.lower():
            return False
    except HTTPError as exc:
        if exc.code != 404:
            raise
        text = ""
    parser = RobotFileParser()
    parser.parse(text.splitlines())
    _ROBOTS[host] = (time.monotonic(), parser)
    return parser.can_fetch(USER_AGENT, url)


def credentials():
    local = engine.read_env(engine.ROOT / ".env")
    return {name: os.getenv(name) or local.get(name, "") for name in ("NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET")}


def configure(payload):
    values = {}
    for name in ("NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET"):
        value = payload.get(name, "")
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{5,160}", value):
            raise engine.PipelineError("네이버 Client ID와 Client Secret을 확인하세요.")
        values[name] = value
    with LOCK:
        path = engine.ROOT / ".env"
        text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
        for name, value in values.items():
            line = name + "=" + value
            if re.search(r"(?m)^\s*" + name + r"\s*=.*$", text):
                text = re.sub(r"(?m)^\s*" + name + r"\s*=.*$", line, text)
            else:
                text = text.rstrip() + "\n" + line + "\n"
        temp = path.with_suffix(".signals.tmp")
        temp.write_text(text, encoding="utf-8")
        temp.replace(path)
        with db() as conn:
            conn.execute("DELETE FROM snapshots WHERE source='naver_news'")
    return {"configured": True, "note": "키를 이 컴퓨터에 저장했습니다. 다음 수집부터 사용합니다."}


def naver_stories(keyword, window_minutes=1440, now=None):
    conf = credentials()
    if not all(conf.values()):
        return []
    now = now or datetime.now(engine.KST)
    url = "https://openapi.naver.com/v1/search/news.json?" + urlencode({"query": keyword, "display": 30, "sort": "date"})
    data = json.loads(fetch(url, {"X-Naver-Client-Id": conf["NAVER_CLIENT_ID"], "X-Naver-Client-Secret": conf["NAVER_CLIENT_SECRET"]}))
    stories = []
    for item in data.get("items", []):
        try:
            published = parsedate_to_datetime(item["pubDate"]).astimezone(engine.KST)
            title = engine.clean(item["title"])
            address = engine.safe_url(item.get("originallink") or item["link"])
            if not 0 <= (now - published).total_seconds() <= window_minutes * 60 or not keyword_search.title_matches(title, keyword):
                continue
            stories.append({"title": title, "url": address, "publisher": urlsplit(address).hostname,
                            "published": published.isoformat(), "type": "news_headline"})
        except (KeyError, ValueError, engine.PipelineError):
            continue
    return stories[:6]


@contextmanager
def db():
    folder = engine.ROOT / "keyword_data"
    folder.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(folder / "signals.sqlite3", timeout=15)
    conn.execute("CREATE TABLE IF NOT EXISTS snapshots (source TEXT, checked TEXT, rows TEXT, status TEXT, PRIMARY KEY(source,checked))")
    conn.execute("CREATE TABLE IF NOT EXISTS items (id TEXT PRIMARY KEY, first_seen TEXT, last_seen TEXT)")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def store(source_id, rows, state, now):
    stamp = now.isoformat()
    with LOCK, db() as conn:
        for row in rows:
            conn.execute("INSERT INTO items VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET last_seen=excluded.last_seen", (row["id"], stamp, stamp))
        conn.execute("INSERT OR REPLACE INTO snapshots VALUES (?,?,?,?)", (source_id, stamp, json.dumps(rows, ensure_ascii=False), json.dumps(state, ensure_ascii=False)))
        cutoff = (now - timedelta(hours=48)).isoformat()
        conn.execute("DELETE FROM snapshots WHERE checked < ?", (cutoff,))
        conn.execute("DELETE FROM items WHERE last_seen < ?", (cutoff,))


def latest(source_id):
    with LOCK, db() as conn:
        row = conn.execute("SELECT checked,rows,status FROM snapshots WHERE source=? ORDER BY checked DESC LIMIT 1", (source_id,)).fetchone()
    return (moment(row[0]), json.loads(row[1]), json.loads(row[2])) if row else None


def collect_source(source, now):
    cached = latest(source["id"])
    if cached and 0 <= (now - cached[0]).total_seconds() < PERIOD:
        return
    rows = []
    state = {"state": "ok", "note": "공개 목록 수집 완료"}
    try:
        if source["id"] == "google":
            trends = engine.parse_trends(engine.fetch_trends(), now)
            for index, trend in enumerate(trends, 1):
                row = observation("google", trend["keyword"], engine.TRENDS_URL + "&" + urlencode({"q": trend["keyword"]}), trend["trend_date"], keyword=trend["keyword"])
                if row:
                    row["trend"] = trend
                    rows.append(row)
        elif source["id"] == "naver_news":
            return
        elif source['id'] == 'blog_interest':
            stories = [s for s in news_pool(now) if blog_performance.assess(s['title'])['score'] > 0
                       and not blog_performance.assess(s['title'])['boilerplate']]
            stories.sort(key=lambda s:(int(moment(s['published']).timestamp()//3600),blog_performance.assess(s['title'])['score'],s['published']),reverse=True)
            rows = [observation(source['id'],s['title'],s['url'],s['published'],publisher=s['publisher']) for s in stories[:60]]
            rows = [row for row in rows if row]
            state['note'] = '기존 언론사 RSS 자료 중 블로그 반응 주제와 맞는 뉴스 · 추가 AI 호출 없음'
        elif not allowed(source.get("endpoint", source["url"])):
            state = {"state": "restricted", "note": "사이트 수집 규칙에 따라 자동 조회 제외"}
        elif source["id"] == "signal":
            rows = parse_signal(fetch(source["endpoint"]), now)
            state["note"] = "시그널 자체 순위 · 네이버 공식 실검·검색량 아님"
            if not rows:
                state = {"state":"unavailable","note":"검색어 목록을 확인하지 못했습니다."}
        else:
            rows = parse_page(source["id"], fetch(source["url"]), now)
            if not rows:
                state = {"state": "unavailable", "note": "목록 구조를 확인하지 못했습니다. 0개를 인기 없음으로 해석하지 않습니다."}
    except HTTPError as exc:
        state = {"state": "error", "note": f"응답 오류 {exc.code} · 다음 수집 때 다시 확인"}
    except Exception:

        state = {"state": "error", "note": "일시적으로 수집하지 못했습니다. 다음 수집 때 다시 확인합니다."}
    store(source["id"], rows, state, now)


def collect(now=None):
    now = now or datetime.now(engine.KST)
    with COLLECT_LOCK:
        sources = [s for s in SOURCES if s["id"] not in {"naver_news", "blog_interest"}]
        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(lambda source: collect_source(source, now), sources))
            list(pool.map(lambda source: collect_press(source, now), PRESS_FEEDS))
        collect_source(next(s for s in SOURCES if s['id']=='blog_interest'),now)
        if all(credentials().values()):
            cached = latest("naver_news")
            if not cached or (now - cached[0]).total_seconds() >= PERIOD:
                seeds = []
                for sid in ("signal", "google", "dcinside", "geeknews"):
                    source_rows = latest(sid)
                    if source_rows:
                        seeds.extend(row["query"] for row in source_rows[1][:3])
                rows, errors = [], 0
                def lookup(query):
                    try:
                        return naver_stories(query, 1440, now)
                    except Exception:
                        return None
                with ThreadPoolExecutor(max_workers=3) as pool:
                    for stories in pool.map(lookup, list(dict.fromkeys(seeds))[:6]):
                        if stories is None:
                            errors += 1
                        else:
                            rows.extend(observation("naver_news", s["title"], s["url"], s["published"], publisher=s["publisher"]) for s in stories)
                rows = list({r["id"]: r for r in rows if r}.values())
                store("naver_news", rows, {"state": "error" if errors and not rows else "ok",
                      "note": "일부 API 요청 실패 · 키 또는 사용 한도 확인" if errors else "발견한 주제의 관련 최신 기사 확인"}, now)


def start_collector():
    global THREAD
    if THREAD and THREAD.is_alive():
        return
    STOP.clear()
    def run():
        while not STOP.is_set():
            try:
                collect()
            except Exception:
                pass
            STOP.wait(PERIOD)
    THREAD = threading.Thread(target=run, name="keyword-observer", daemon=True)
    THREAD.start()


def activity(row, checked, window, conn):
    cutoff = checked - timedelta(minutes=window)
    samples = conn.execute("SELECT checked,rows FROM snapshots WHERE source=? AND checked<? AND checked>=? ORDER BY checked DESC",
                           (row["source_id"], checked.isoformat(), (cutoff - timedelta(minutes=PERIOD / 60)).isoformat())).fetchall()

    for stamp, raw in samples:
        date = moment(stamp)
        if date > cutoff or (cutoff - date).total_seconds() > PERIOD:
            continue
        previous = next((p for p in json.loads(raw) if p["id"] == row["id"]), None)
        if not previous:
            continue
        changes = {key: row["metrics"][key] - value for key, value in previous["metrics"].items()
                   if key in row["metrics"] and row["metrics"][key] >= value}
        jump = previous["rank"] - row["rank"] if previous.get("rank") and row.get("rank") else 0
        return {"delta": changes, "rank_jump": jump, "minutes": round((checked - date).total_seconds() / 60, 1)}
    return None


def status():
    statuses = []
    for source in SOURCES:
        item = {k: source[k] for k in ("id", "name", "kind", "url")}
        cached = latest(source["id"])
        item.update(cached[2] | {"checked_at": cached[0].isoformat(), "count": len(cached[1])} if cached else
                    {"state": "waiting", "note": "첫 수집 대기", "count": 0, "checked_at": None})
        if source["id"] == "naver_news" and not all(credentials().values()):
            item.update(state="needs_key", note="연결 관리에서 네이버 검색 API 키를 입력하세요.")
        statuses.append(item)
    return {"sources": statuses, "interval_minutes": PERIOD // 60, "naver_configured": all(credentials().values()), "version": 3}


def balanced_candidates(candidates):
    """한 출처가 목록을 다 채우지 않게 번갈아 추출"""
    queues = {}
    for candidate in sorted(candidates, key=lambda c: (c["score"]+c.get('blog_interest',{}).get('score',0), c["trend_date"]), reverse=True):
        queues.setdefault(candidate["source_id"], []).append(candidate)
    result = []
    for index in range(max((len(queue) for queue in queues.values()), default=0)):
        result.extend(queue[index] for queue in queues.values() if index < len(queue))
    return result


def news_pool(now):
    """최신 목록에서 사라진 기사도 검색할 수 있게 남겨 둔다"""
    stories = {}
    with LOCK, db() as conn:
        for source in SOURCES + PRESS_FEEDS:
            if source['kind'] != 'news':
                continue
            snapshots = conn.execute('SELECT rows,status FROM snapshots WHERE source=? AND checked>=? ORDER BY checked DESC LIMIT 288',
                                     (source['id'], (now-timedelta(hours=24)).isoformat())).fetchall()
            for raw, state in snapshots:
                if json.loads(state).get('state') != 'ok':
                    continue
                for row in json.loads(raw):
                    stamp = moment(row.get('published'))
                    if not row.get('manual') and stamp and 0 <= (now-stamp).total_seconds() <= 86400:
                        stories.setdefault(row['url'], {'title':row['title'], 'url':row['url'], 'published':row['published'],
                                                       'publisher':row.get('publisher') or source['name'], 'type':'news_headline'})
        conn.execute('CREATE TABLE IF NOT EXISTS news_search_cache (query TEXT PRIMARY KEY, checked TEXT, stories TEXT, error TEXT)')
        for checked, raw in conn.execute('SELECT checked,stories FROM news_search_cache WHERE checked>=?', ((now-timedelta(hours=24)).isoformat(),)):
            for story in json.loads(raw):
                date = moment(story.get('published'))
                if date and 0 <= (now-date).total_seconds() <= 86400:
                    stories.setdefault(story['url'], story)
    return list(stories.values())


def lookup_news(query, now):
    with LOCK, db() as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS news_search_cache (query TEXT PRIMARY KEY, checked TEXT, stories TEXT, error TEXT)')
        cached = conn.execute('SELECT checked,stories,error FROM news_search_cache WHERE query=?',(query,)).fetchone()
    if cached and 0 <= (now-moment(cached[0])).total_seconds() < PERIOD:
        return json.loads(cached[1]), cached[2]
    error, stories = '', []
    try:
        stories = naver_stories(query,1440,now)
        if not stories: stories = keyword_search.news_stories(query,1440,now)
    except Exception:
        error = '추가 뉴스 검색을 완료하지 못했습니다. 수집된 보도만 대조했습니다.'
    with LOCK, db() as conn:
        conn.execute('INSERT OR REPLACE INTO news_search_cache VALUES (?,?,?,?)',(query,now.isoformat(),json.dumps(stories,ensure_ascii=False),error))
        conn.execute('DELETE FROM news_search_cache WHERE query NOT IN (SELECT query FROM news_search_cache ORDER BY checked DESC LIMIT 64)')
    return stories,error


def expand_news(candidates, now):
    queries = []
    with_event, others = [], []
    for c in candidates:
        words = news_screening.tokens(c['observations'][0]['title'])
        (with_event if any(w.startswith(event) for w in words for event in news_screening.EVENTS) else others).append(c)
    for c in balanced_candidates(with_event) + balanced_candidates(others):
        if c['signal_kind'] not in {'community','search'}: continue
        title = c['observations'][0]['title']
        if len(news_screening.tokens(title)) < 3: continue
        query = news_screening.search_query(title)
        if query not in queries: queries.append(query)
        if len(queries) >= 8: break
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda q:lookup_news(q,now),queries))
    return {'searched_topics':len(queries),'search_failures':sum(bool(r[1]) for r in results)}


def attach_news(candidate, stories, window_minutes, now):
    title = candidate['observations'][0]['title']
    own_url = candidate['observations'][0]['url'] if candidate['signal_kind'] == 'news' and not candidate.get('manual') else None
    candidate['news_check'] = news_screening.assess(title, stories, window_minutes, now, own_url)
    return candidate


def resolve_observation(keyword, source_id=None):
    """서버가 수집한 기록에서 선택한 주제를 검색"""
    now = datetime.now(engine.KST)
    sources = sorted(SOURCES, key=lambda s: s['id'] != source_id)
    with LOCK, db() as conn:
        for source in sources:
            records = conn.execute(
                'SELECT rows,status FROM snapshots WHERE source=? AND checked>=? ORDER BY checked DESC LIMIT 576',
                (source['id'], (now-timedelta(hours=48)).isoformat())).fetchall()
            for raw, state in records:
                if json.loads(state).get('state') != 'ok':
                    continue
                row = next((r for r in json.loads(raw) if r['keyword'] == keyword), None)
                if row:
                    return row, source
    return None, None


def check_news(candidate, window_minutes=180):
    """보관된 주제로 추가 자료를 검색"""
    keyword_search.validate_window(window_minutes)
    keyword = engine.clean(candidate.get('keyword', ''))
    row, source = resolve_observation(keyword, candidate.get('source_id'))
    if not row:
        raise engine.PipelineError('주제 목록을 새로 탐색한 뒤 다시 확인하세요.')
    now = datetime.now(engine.KST)
    query = news_screening.search_query(row['title'])
    stories, error = news_pool(now), ''
    if len(query) >= 2:
        extra,error = lookup_news(query,now)
        stories += extra
    result = news_screening.assess(row['title'], stories, window_minutes, now,
                                  row['url'] if source['kind'] == 'news' and not row.get('manual') else None)
    result.update(checked_at=now.isoformat(), search_query=query, error=error)
    return result


def discover(seeds=None, window_minutes=180, providers=None, now=None, refresh=True):
    keyword_search.validate_window(window_minutes)
    if not isinstance(seeds or [], list) or len(seeds or []) > 8 or any(not isinstance(s, str) or len(s) > 60 for s in (seeds or [])):
        raise engine.PipelineError("키워드 필터 형식을 확인하세요.")
    ids = {s["id"] for s in SOURCES}
    if providers is not None and (not isinstance(providers, list) or not providers or any(not isinstance(p, str) or p not in ids for p in providers)):
        raise engine.PipelineError("탐색할 출처를 확인하세요.")
    now = now or datetime.now(engine.KST)
    if refresh:
        collect(now)
    candidates = []
    source_info = status()
    with LOCK, db() as conn:
        for source in SOURCES:
            current = latest(source["id"])
            if not current or (current[2].get("state") != "manual" and (now - current[0]).total_seconds() > PERIOD * 3):
                continue
            checked, rows, source_state = current
            if source_state["state"] not in {"ok", "manual"}:
                continue
            for row in rows:
                history = conn.execute("SELECT first_seen FROM items WHERE id=?", (row["id"],)).fetchone()
                first_seen = history[0] if history else checked.isoformat()
                published = moment(row.get("published"))
                recent_post = published and 0 <= (now - published).total_seconds() <= window_minutes * 60
                delta = activity(row, checked, window_minutes, conn)
                changing = delta and (any(v > 0 for v in delta["delta"].values()) or delta["rank_jump"] > 0)
                seen = moment(first_seen)
                recently_seen = seen and 0 <= (now - seen).total_seconds() <= window_minutes * 60
                # 늦게 발견한 옛 글을 새 글로 제외
                if source["id"] == "google":
                    if not recent_post:
                        continue
                elif not recent_post and not changing and not (published is None and recently_seen):
                    continue
                key = row["keyword"]
                if seeds and not any(s.casefold() in (key + " " + row["title"]).casefold() for s in seeds):
                    continue
                basis = "recent_activity" if changing else "recent_post" if recent_post else "recent_discovery"
                label = {"recent_activity": "반응 증가", "recent_post": "최근 게시", "recent_discovery": "최근 발견 · 작성 시각 미제공"}[basis]
                if source["id"] == "google":
                    label, basis = "검색 급상승 시작", "search"
                elif source["id"] == "signal":
                    label = "검색어 순위 상승" if changing else "검색어 목록 최초 관측"
                if row.get("manual"):
                    label = "직접 추가 · 원본 순위 미검증"
                trend = row.get("trend", {})
                date = checked.isoformat() if changing else published.isoformat() if recent_post else first_seen
                post = {"title": row["title"], "url": row["url"], "publisher": row.get("publisher") or source["name"], "published": row.get("published"), "type": "news_headline"}
                articles = trend.get("related_articles", []) or ([post] if source["kind"] == "news" and not row.get("manual") else [])
                description = f'{source["name"]}에서 ‘{row["title"]}’ 주제가 확인됐습니다. '
                if changing:
                    parts = [f'{ {"views": "조회", "comments": "댓글", "votes": "추천"}[k]} +{v:,}' for k, v in delta["delta"].items() if v > 0]
                    if delta["rank_jump"] > 0:
                        parts.append(f'순위 {delta["rank_jump"]}단계 상승')
                    description += f'실제 관측 {delta["minutes"]:g}분 동안 ' + ", ".join(parts) + "."
                elif delta:
                    description += f'관측 {delta["minutes"]:g}분 동안 증가한 반응은 없습니다.'
                else:
                    description += "아직 선택한 기간을 비교할 기록이 없어 증가량은 미제공입니다."
                candidate = {"keyword": key, "query": row["query"], "origin": "multi", "window_minutes": window_minutes,
                             "signal": label, "signal_kind": source["kind"], "time_basis": basis, "trend_date": date,
                             "source_id": source["id"], "source_name": source["name"], "source_url": row["url"],
                             "observed_at": checked.isoformat(), "first_seen": first_seen, "published_at": row.get("published"),
                             "metrics": row["metrics"], "activity": delta, "rank": row.get("rank"), "manual": row.get("manual", False),
                             "traffic_label": trend.get("traffic_label", "검색량 미제공"), "traffic_floor": trend.get("traffic_floor"),
                             "related_articles": articles, "observations": [{"title": row["title"], "url": row["url"], "source": source["name"], "source_id": source["id"]}],
                             "category": engine.classify_trend(key, [{"title": row["title"]}]),
                             "context": {"summary": description, "scope": "검색량·사실 확인을 뜻하지 않는 발견 신호입니다. 커뮤니티와 위키의 주장은 기사·공식 원문으로 확인합니다."},
                             "score": (2 if changing else 1 if recent_post else 0)}
                if source["id"] != "google":
                    candidate["category"]["basis"] = "키워드·원본 글 제목으로 추정한 자체 분류"
                if source["id"] == "signal":
                    candidate["provider_reported_at"] = row.get("provider_reported_at")
                    candidate["context"]["scope"] += " 시그널 자체 순위이며 네이버 공식 실검이나 검색 횟수가 아닙니다. 목록 관측 시각은 검색 급상승 시작 시각이 아닙니다."
                candidates.append(candidate)

    observed_candidates = candidates
    if providers is not None:
        candidates = [c for c in candidates if c["source_id"] in providers]
    groups = {}
    for candidate in candidates:
        normalized = re.sub(r"[\W_]+", "", candidate["observations"][0]["title"].casefold())
        if normalized in groups:
            target = groups[normalized]
            target["observations"].extend(candidate["observations"])
            target["related_articles"].extend(candidate["related_articles"])
        else:
            groups[normalized] = candidate
    news_coverage = expand_news(list(groups.values()),now) if refresh else {'searched_topics':0,'search_failures':0}
    pool = news_pool(now)
    candidates = balanced_candidates(blog_performance.annotate(attach_news(c, pool, window_minutes, now))
                                     for c in groups.values() if not blog_performance.NOTICE.search(c['keyword']))


    for candidate in candidates:
        mentions = []
        if candidate["signal_kind"] == "search":
            for other in observed_candidates:
                if other is candidate or other["signal_kind"] == "search":
                    continue
                if keyword_search.title_matches(other["observations"][0]["title"], candidate["keyword"]):
                    mentions.extend(other["observations"])
        candidate["mentions"] = mentions[:12]
    return {"mode": "multi", "checked_at": now.isoformat(), "window_minutes": window_minutes,
            "candidates": candidates, "sources": source_info["sources"], "interval_minutes": PERIOD // 60,
            "news_coverage": news_coverage, "blog_performance": {k:v for k,v in blog_performance.profile().items() if k!='groups'},
            "categories": [{"id": c["id"], "label": c["label"]} for c in engine.TREND_CATEGORIES],
            "usage": {}, "trend_error": "", "notes": ["검색량과 뉴스·커뮤니티 반응은 서로 다른 지표입니다.",
              "증가량은 저장된 관측값을 비교합니다. 데이터가 쌓이기 전에는 증가량을 제공하지 않습니다."]}


def candidate_sources(candidate):
    """커뮤니티 글은 주제를 찾을 때 쓰고 초안에는 기사 원문을 전달"""
    import news_sources

    keyword = engine.clean(candidate.get("keyword", ""))
    if not 2 <= len(keyword) <= 80:
        raise engine.PipelineError("키워드를 확인하세요.")
    row, selected_source = resolve_observation(keyword, candidate.get('source_id'))
    stories = []
    if row:
        stories = row.get("trend", {}).get("related_articles", [])[:6]
        if selected_source['kind'] == 'news' and not row.get('manual'):
            stories = [{"title": row["title"], "url": row["url"], "published": row["published"], "publisher": row["publisher"], "type": "news_headline"}]
    query = row["query"] if row else keyword
    now = datetime.now(engine.KST)
    strict_recent = row and next(s['kind'] for s in SOURCES if s['id']==row['source_id']) == 'community'
    window = keyword_search.validate_window(candidate.get('window_minutes', 180)) if strict_recent else 1440
    if row:
        matches = news_screening.assess(row['title'], news_pool(now), window, now)['articles']
        stories.extend(matches)
    for source in SOURCES + PRESS_FEEDS:
        if source["kind"] != "news":
            continue
        cached = latest(source["id"])
        if not cached or (now-cached[0]).total_seconds() > PERIOD*3:
            continue
        for item in cached[1]:
            stamp = moment(item.get("published"))
            if not item.get("manual") and stamp and 0 <= (now-stamp).total_seconds() <= 86400 and keyword_search.title_matches(item["title"], query):
                stories.append({"title":item["title"],"url":item["url"],"published":item["published"],"publisher":item["publisher"],"type":"news_headline"})
    stories = list({s["url"]:s for s in stories}.values())
    readable = lambda rows: [s for s in rows if urlsplit(s["url"]).hostname != "news.google.com"]
    # 기사 두 건이 같은 매체라면 다른 매체를 더 검색
    if len({engine.publisher_key(s["url"]) for s in readable(stories)}) < 2:
        search_query = news_screening.search_query(row['title']) if row else query
        try:
            extra = naver_stories(search_query, window)
        except Exception:
            extra = []
        if not extra:
            extra = keyword_search.news_stories(search_query, window)

        stories = list({s["url"]: s for s in stories[:6] + extra + stories[6:]}.values())[:12]
    if strict_recent:
        stories = [s for s in news_screening.assess(row['title'], stories, window, now)['articles'] if s['within_window']]

    originals = news_sources.enrich(readable(stories))
    if strict_recent:
        originals = [s for s in originals if moment(s.get('published')) and 0 <= (now-moment(s['published'])).total_seconds() <= window*60]
    if originals:
        return originals
    return [{"id": i, "title": s["title"], "url": s["url"], "text": s["title"], "publisher": s.get("publisher", ""),
             "published": s.get("published", ""), "type": "news_headline", "material_scope": "기사 제목만 확인 · 본문 사실 확인 전"}
            for i, s in enumerate(stories[:3], 1)]
