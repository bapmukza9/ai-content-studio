"""시간 범위에 맞는 키워드와 관련 기사를 검색"""
import math
import re
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import Request, urlopen

import engine

WINDOWS = (10, 30, 60, 180, 360, 720, 1440)
_CACHE = {}
_LOCK = threading.Lock()


def validate_window(value=180):
    if type(value) is not int or value not in WINDOWS:
        raise engine.PipelineError("시간 범위는 10분·30분·1시간·3시간·6시간·12시간·하루 중 선택하세요.")
    return value


def recent(candidates, window_minutes=180, now=None):
    validate_window(window_minutes)
    now = now or datetime.now(engine.KST)
    result = []
    for candidate in candidates:
        try:
            date = datetime.fromisoformat(candidate["trend_date"])
            age = (now - date).total_seconds()
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= age <= window_minutes * 60:
            result.append(candidate)
    return sorted(result, key=lambda c: (c["trend_date"], c.get("traffic_floor") or 0), reverse=True)


def news_url(keyword, window_minutes):
    query = ' '.join('"' + word + '"' for word in keyword.replace('"', '').split()) + ' when:' + str(math.ceil(window_minutes / 60)) + 'h'
    return "https://news.google.com/rss/search?" + urlencode({"q": query, "hl": "ko", "gl": "KR", "ceid": "KR:ko"})


def title_matches(title, keyword):

    compact = lambda text: re.sub(r"[\W_]+", "", text.casefold())
    title = compact(title)
    terms = [compact(term) for term in keyword.split()]
    return bool(terms) and all(term and term in title for term in terms)


def parse_news(raw, window_minutes, now=None, keyword=None):
    validate_window(window_minutes)
    now = now or datetime.now(engine.KST)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise engine.PipelineError("관련 뉴스 RSS 형식이 잘못됐습니다.") from None
    if root.tag != "rss":
        raise engine.PipelineError("관련 뉴스 RSS가 아닙니다.")
    stories, seen = [], set()
    for item in root.findall("./channel/item")[:100]:
        title = engine.clean(item.findtext("title", ""))
        address = item.findtext("link", "")
        try:
            engine.safe_url(address)
            date = parsedate_to_datetime(item.findtext("pubDate", "")).astimezone(engine.KST)
            if not 0 <= (now - date).total_seconds() <= window_minutes * 60:
                continue
        except (engine.PipelineError, ValueError, TypeError, OverflowError):
            continue
        if not title or address in seen:
            continue
        if keyword and not title_matches(title, keyword):
            continue
        seen.add(address)
        stories.append({"title": title, "url": address, "publisher": engine.clean(item.findtext("source", "")),
                        "published": date.isoformat(), "type": "news_headline"})
    return sorted(stories, key=lambda s: s["published"], reverse=True)[:6]


def news_stories(keyword, window_minutes=1440, now=None):
    validate_window(window_minutes)
    if not isinstance(keyword, str):
        raise engine.PipelineError("직접 검색할 키워드를 1~80자로 입력하세요.")
    keyword = engine.clean(keyword)
    if not 1 <= len(keyword) <= 80:
        raise engine.PipelineError("직접 검색할 키워드를 1~80자로 입력하세요.")
    now = now or datetime.now(engine.KST)
    key = (keyword, window_minutes)
    with _LOCK:
        cached = _CACHE.get(key)
    # 캐시에 있더라도 선택한 시간 범위를 지난 기사는 뺀다
    if cached and time.monotonic() - cached[0] < 120:
        return parse_news(cached[1], window_minutes, now, keyword)
    try:
        with urlopen(Request(news_url(keyword, window_minutes), headers={"User-Agent": "BlogResearchLab/1.0"}), timeout=12) as response:
            raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise engine.PipelineError("관련 뉴스 응답 크기가 너무 큽니다.")
    except engine.PipelineError:
        raise
    except Exception:
        raise engine.PipelineError("관련 뉴스를 가져오지 못했습니다. 네트워크를 확인하거나 다시 검색하세요.") from None
    stories = parse_news(raw, window_minutes, now, keyword)
    with _LOCK:
        if len(_CACHE) >= 64:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = (time.monotonic(), raw)
    return stories


def search(keyword, window_minutes=180, now=None):
    validate_window(window_minutes)
    if not isinstance(keyword, str):
        raise engine.PipelineError("직접 검색할 키워드를 1~80자로 입력하세요.")
    keyword = engine.clean(keyword)
    if not 1 <= len(keyword) <= 80:
        raise engine.PipelineError("직접 검색할 키워드를 1~80자로 입력하세요.")
    now = now or datetime.now(engine.KST)
    stories = news_stories(keyword, window_minutes, now)
    candidate = {"keyword": keyword, "origin": "manual", "window_minutes": window_minutes,
                 "traffic_label": "검색량 미제공", "traffic_floor": None, "trend_date": None,
                 "signal": "직접 입력한 키워드", "related_articles": stories,
                 "category": engine.classify_trend(keyword, stories),
                 "context": {"summary": f"선택한 시간 범위에서 관련 뉴스 {len(stories)}건을 찾았습니다.",
                             "scope": "뉴스 발행 시각 기준의 검색 결과입니다. 기사 제목과 원문 링크만 제공하며, 인기 검색량이나 원문 사실관계를 확인한 결과는 아닙니다."}}
    return {"candidate": candidate, "checked_at": now.isoformat(), "window_minutes": window_minutes,
            "search_url": "https://news.google.com/search?" + urlencode({"q": keyword, "hl": "ko", "gl": "KR", "ceid": "KR:ko"})}


def bing_stories(keyword, window_minutes=1440, now=None):
    """검색 결과에서 언론사 원문 주소를 검색"""
    validate_window(window_minutes)
    keyword = engine.clean(keyword)
    if not 1 <= len(keyword) <= 80:
        raise engine.PipelineError("직접 검색할 키워드를 1~80자로 입력하세요.")
    now = now or datetime.now(engine.KST)
    key = ('bing', keyword, window_minutes)
    with _LOCK:
        cached = _CACHE.get(key)
    if cached and time.monotonic() - cached[0] < 120:
        raw = cached[1]
    else:
        address = 'https://www.bing.com/news/search?' + urlencode({'q':keyword,'format':'rss','setlang':'ko-kr'})
        try:
            with urlopen(Request(address, headers={'User-Agent':'BlogResearchLab/1.0'}),timeout=12) as response:
                raw = response.read(2_000_001)
            if len(raw)>2_000_000:
                return []
        except Exception:
            return []
        with _LOCK:
            if len(_CACHE)>=64:
                _CACHE.pop(next(iter(_CACHE)))
            _CACHE[key]=(time.monotonic(),raw)
    try:
        root = ET.fromstring(raw)
        for item in root.findall('./channel/item'):
            link = item.find('link')
            if link is None:
                continue
            parsed = urlsplit(link.text or '')

            if parsed.hostname == 'www.bing.com' and parsed.path == '/news/apiclick.aspx':
                link.text = parse_qs(parsed.query).get('url',[''])[0]
            if urlsplit(link.text or '').hostname in {'www.bing.com','news.google.com'}:
                link.text = ''
        return parse_news(ET.tostring(root),window_minutes,now,keyword)
    except (ET.ParseError,ValueError,engine.PipelineError):
        return []


def direct_news_stories(keyword,window_minutes=1440,now=None):
    import keyword_signals
    try:
        stories=keyword_signals.naver_stories(keyword,window_minutes,now)
    except engine.PipelineError:
        stories=[]
    if len({engine.publisher_key(s['url']) for s in stories})<2:
        stories += bing_stories(keyword,window_minutes,now)
    return list({s['url']:s for s in stories}.values())[:12]
