"""공개 기사 본문 수집 및 매체별 분류"""
import html
import json
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

class ArticleParser(HTMLParser):
    def __init__(self, strict=True):
        super().__init__(convert_charrefs=True)
        self.stack = []; self.parts = []; self.scripts = []; self.script = None
        self.active = 0; self.skip = 0; self.published = ""; self.strict = strict

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and attrs.get("property") in {"article:published_time", "og:article:published_time"}:
            self.published = attrs.get("content", "")
        if tag == "script" and attrs.get("type") == "application/ld+json": self.script = []
        marker = (attrs.get("id", "") + " " + attrs.get("class", "")).lower()
        starts = not self.active and (attrs.get("itemprop") == "articleBody" or (not self.strict and
            any(x in marker.split() for x in ["article_txt", "article-body", "article_body", "articlebody", "newsct_article", "story-news"])))
        hidden = tag in {"script", "style", "nav", "aside", "figure"} or attrs.get("aria-hidden") == "true" or any(
            word.startswith(('ads-', 'advertisement')) for word in marker.split())
        if tag in {"br", "hr"}: self.parts.append("\n"); return
        if tag in {"meta", "link", "img", "input", "source"}: return
        self.stack.append((tag, starts, hidden))
        if starts: self.active += 1
        if hidden: self.skip += 1

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            self.scripts.append("".join(self.script)); self.script = None
        match = next((i for i in range(len(self.stack)-1, -1, -1) if self.stack[i][0] == tag), None)
        if match is None: return
        for _, starts, hidden in self.stack[match:]:
            if starts: self.active -= 1
            if hidden: self.skip -= 1
        del self.stack[match:]
        if tag in {"p", "div", "article"}: self.parts.append("\n")

    def handle_data(self, data):
        if self.script is not None: self.script.append(data)
        if self.active and not self.skip: self.parts.append(data)

    def article(self):
        # 기사 본문 필드가 있으면 화면 전체에서 긁은 텍스트보다 먼저 사용
        def walk(value):
            if isinstance(value, dict):
                body = value.get("articleBody")
                if isinstance(body, str) and len(body) >= 120: return body
                for child in value.values():
                    result = walk(child)
                    if result: return result
            if isinstance(value, list):
                for child in value:
                    result = walk(child)
                    if result: return result
            return ""
        for item in self.scripts:
            try:
                body = walk(json.loads(item))
                if body: return re.sub(r"\s+", " ", body).strip()
            except ValueError: pass
        return re.sub(r"\s+", " ", "".join(self.parts)).strip()

def fusion_article(page):
    """퓨전 형식 페이지에 담긴 본문과 발행 시각을 읽기"""
    marker = page.find("Fusion.globalContent=")
    if marker < 0: return None
    try:
        content, _ = json.JSONDecoder().raw_decode(page, marker + len("Fusion.globalContent="))
    except ValueError:
        return None
    if not isinstance(content, dict): return None
    blocks = [row.get("content", "") for row in content.get("content_elements", [])
              if isinstance(row, dict) and row.get("type") == "text" and isinstance(row.get("content"), str)]

    text = re.sub(r"\s+", " ", html.unescape(" ".join(re.sub(r"<br\s*/?>", " ", b) for b in blocks))).strip()
    text = re.sub(r"<[^>]+>", "", text)
    published = content.get("first_publish_date") or content.get("display_date") or ""
    try:
        import engine
        published = engine.datetime.fromisoformat(published.replace("Z", "+00:00")).astimezone(engine.KST).isoformat()
    except (AttributeError, TypeError, ValueError):
        published = ""
    return (text, published) if text else None

def retrieve(story, identifier):
    import engine, media
    address = media.public_url(story["url"])
    base = urlsplit(address)
    robots = f"{base.scheme}://{base.netloc}/robots.txt"
    # 접근 규칙을 확인하지 못한 주소는 이번 수집에서 건너뛰기
    try:
        raw, _, _ = media.fetch(robots, 200000)
        parser = RobotFileParser(); parser.parse(raw.decode("utf-8", "replace").splitlines())
        if not parser.can_fetch("BlogResearchLab", address): return None
    except engine.PipelineError:
        return None
    raw, mime, final = media.fetch(address, 2_000_000)
    if "text/html" not in mime: return None
    try: decoded = raw.decode("utf-8")
    except UnicodeDecodeError: decoded = raw.decode("cp949", "replace")
    parser = ArticleParser(); parser.feed(decoded)
    text = parser.article()
    if len(text) < 120:
        parser = ArticleParser(strict=False); parser.feed(decoded); text = parser.article()
    if len(text) < 120:
        # Arc/Fusion sites (e.g
        fusion = fusion_article(decoded)
        if fusion:
            text, parser.published = fusion
    if len(text) < 120: return None
    return {"id": identifier, "title": story["title"], "url": final, "publisher": story.get("publisher", ""),
            "type": "news_article", "text": text[:12000], "published": parser.published or story.get('published', ''),
            "published_basis": "원문 메타데이터" if parser.published else "언론사 목록 / 뉴스 검색 발행 시각",
            "retrieved_at": engine.datetime.now(engine.KST).isoformat(), "material_scope": "공개 기사 원문 본문 확인"}

def enrich(stories, limit=3, attempts=6):
    """여러 매체의 원문부터 읽고 실패한 기사는 다음 후보로 보충"""
    from engine import PipelineError, publisher_key
    first, rest, seen = [], [], set()
    for story in stories:
        key = publisher_key(story["url"])
        (rest if key in seen else first).append(story)
        seen.add(key)
    result = []
    for story in (first + rest)[:attempts]:
        if len(result) >= limit: break
        try:
            item = retrieve(story, len(result)+1)
            if item: result.append(item)
        except PipelineError: continue
    return result
