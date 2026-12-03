"""사진을 찾아 저장하고 글에서 쓸 수 있는지 확인"""
import base64
import hashlib
import html
import io
import ipaddress
import json
import re
import socket
import threading
import os
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PIL import Image, ImageOps, ImageStat, UnidentifiedImageError

import engine

ROOT = engine.ROOT
MAX_BYTES = 8 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 24_000_000
PHOTO_DOWNLOADS = threading.Semaphore(3)
ASSET_LOCKS = {}
LOCKS_LOCK = threading.Lock()


def public_url(value):
    value = engine.safe_url(value)
    parsed = urlsplit(value)
    if parsed.password or parsed.port not in (None, 80, 443) or len(value) > 4000:
        raise engine.PipelineError("공개 웹사이트의 사진 주소만 입력하세요.")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(row[4][0]).is_global for row in addresses):
            raise engine.PipelineError("로컬·내부 주소의 사진은 불러올 수 없습니다.")
    except (socket.gaierror, ValueError):
        raise engine.PipelineError("사진 서버 주소를 확인하세요.") from None
    return value


class PublicRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, public_url(newurl))


def fetch(url, limit=MAX_BYTES):
    try:
        req = Request(public_url(url), headers={"User-Agent": "BlogResearchLab/1.0 (local graduation project)", "Accept": "*/*"})
        with build_opener(PublicRedirect()).open(req, timeout=18) as response:
            body = response.read(limit + 1)
            if len(body) > limit:
                raise engine.PipelineError("사진이 너무 큽니다. 8MB 이하 파일을 사용하세요.")
            return body, response.headers.get("Content-Type", ""), response.geturl()
    except engine.PipelineError:
        raise
    except Exception:
        raise engine.PipelineError("사진을 불러오지 못했습니다. 직접 업로드하거나 다른 주소를 선택하세요.") from None


def path(identifier):
    if not isinstance(identifier, str) or not re.fullmatch(r"[a-f0-9]{24}", identifier):
        raise engine.PipelineError("사진 번호를 확인하세요.")
    return ROOT / "media" / identifier


def metadata(identifier):
    try:
        return json.loads(path(identifier).with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise engine.PipelineError("사진 정보를 찾지 못했습니다.") from None


def cache(item):
    identifier = hashlib.sha256((item["image_url"] + item["source_url"]).encode()).hexdigest()[:24]
    target = path(identifier)
    target.parent.mkdir(parents=True, exist_ok=True)

    if target.with_suffix(".json").exists():
        saved = metadata(identifier)
        if item.get("original_url") and not saved.get("original_url"):
            saved["original_url"] = item["original_url"]
            target.with_suffix(".json").write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
        return saved
    item = {"id": identifier, **item}
    target.with_suffix(".json").write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")
    return item


def verify_image(raw):
    if not raw or len(raw) > MAX_BYTES:
        raise engine.PipelineError("사진은 8MB 이하로 선택하세요.")
    try:
        with Image.open(io.BytesIO(raw)) as picture:
            if picture.format not in {"JPEG", "PNG", "WEBP"}:
                raise engine.PipelineError("JPG, PNG, WebP 사진을 선택하세요.")
            width, height = picture.size
            if width * height > 24_000_000:
                raise engine.PipelineError("사진 해상도가 너무 큽니다. 2400만 화소 이하로 선택하세요.")
            fmt = picture.format
            picture.verify()
        return {"mime": {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}[fmt], "width": width, "height": height}
    except engine.PipelineError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise engine.PipelineError("유효한 JPG, PNG, WebP 파일을 선택하세요.") from None


def asset(identifier):
    with LOCKS_LOCK:
        lock = ASSET_LOCKS.setdefault(identifier, threading.Lock())
    with lock:
        item = metadata(identifier)
        target = path(identifier).with_suffix(".bin")
        if not target.exists():
            with PHOTO_DOWNLOADS:
                try:
                    raw, _, _ = fetch(item["image_url"])
                except engine.PipelineError:
                    if not item.get("original_url") or item["original_url"] == item["image_url"]:
                        raise
                    raw, _, _ = fetch(item["original_url"])
            details = verify_image(raw)
            target.write_bytes(raw)
            item.update(details)
            path(identifier).with_suffix(".json").write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")
        return target.read_bytes(), item["mime"]


def import_candidate(identifier, confirmed=False):
    item = metadata(identifier)
    news = item.get("provider") == "news"
    if not news and not item.get("reusable") and confirmed is not True:
        raise engine.PipelineError("이 사진을 블로그에 사용할 권한을 확인해 주세요.")
    asset(identifier)
    item = metadata(identifier)
    return {"asset_id": identifier, "caption": "", "alt": item["title"], "after": -1,
            "rights_confirmed": bool(item.get("reusable") or confirmed is True),
            "source_selected": news}


def upload(payload):
    if payload.get("confirmed") is not True:
        raise engine.PipelineError("직접 촬영했거나 사용 허락을 받은 사진인지 확인해 주세요.")
    try:
        raw = base64.b64decode(payload.get("data", ""), validate=True)
    except (ValueError, TypeError):
        raise engine.PipelineError("사진 파일 형식이 잘못됐습니다.") from None
    details = verify_image(raw)
    identifier = hashlib.sha256(raw).hexdigest()[:24]
    target = path(identifier)
    target.parent.mkdir(parents=True, exist_ok=True)
    title = engine.clean(payload.get("name", "직접 추가한 사진"))[:180]

    item = {"id": identifier, "title": title, "source_url": "", "image_url": "", "credit": "사용자가 업로드한 사진", "license": "사용자 사용 권한 확인", "license_url": "", "provider": "upload", "reusable": False, **details}
    target.with_suffix(".bin").write_bytes(raw)
    target.with_suffix(".json").write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")
    return {"asset_id": identifier, "caption": "", "alt": title, "after": -1, "rights_confirmed": True}


def direct(payload):
    if payload.get("confirmed") is not True:
        raise engine.PipelineError("사진 사용 권한을 확인해 주세요.")
    image = public_url(payload.get("image_url", ""))
    source = public_url(payload.get("source_url") or image)
    item = cache({"title": engine.clean(payload.get("title", "직접 추가한 사진"))[:180], "source_url": source, "image_url": image, "credit": engine.clean(payload.get("credit", ""))[:180] or "원문 출처 참조", "license": "사용자가 사용 권한 확인", "license_url": "", "provider": "direct", "reusable": False})
    return import_candidate(item["id"], True)


def search_commons(query):
    query = engine.clean(query)[:100]
    if not query:
        raise engine.PipelineError("사진 검색어를 입력하세요.")
    url = "https://commons.wikimedia.org/w/api.php?" + urlencode({"action": "query", "format": "json", "generator": "search", "gsrsearch": query + " filetype:bitmap", "gsrnamespace": 6, "gsrlimit": 12, "prop": "imageinfo", "iiprop": "url|mime|extmetadata", "iiurlwidth": 960})
    raw, _, _ = fetch(url, 2_000_000)
    try:
        data = json.loads(raw)
    except ValueError:
        raise engine.PipelineError("사진 검색 응답을 확인할 수 없습니다.") from None
    rows = []
    for page in sorted(data.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 999)):
        info = (page.get("imageinfo") or [{}])[0]
        if info.get("mime") not in {"image/jpeg", "image/png", "image/webp"}:
            continue
        meta = info.get("extmetadata", {})
        get = lambda key: engine.clean(meta.get(key, {}).get("value", ""))
        license_ = get("LicenseShortName")
        reusable = license_.lower().startswith(("cc by-sa", "cc by ", "cc0", "public domain", "pd"))
        if not reusable:
            continue
        rows.append(with_rights(cache({"title": engine.clean(page.get("title", "").removeprefix("File:")), "image_url": info.get("thumburl") or info["url"], "original_url": info["url"], "source_url": info["descriptionurl"], "credit": get("Artist")[:300] or get("Credit")[:300], "license": license_, "license_url": get("LicenseUrl"), "provider": "commons", "reusable": True})))
    return {"images": rows, "notes": "파일별 이용 조건과 출처를 확인하세요. 사진이 글의 사건·시점과 관련 있는지도 확인해야 합니다."}


RIGHTS = {
    "commons": ("safe", "안전 · CC 라이선스"),
    "gongu": ("safe", "안전 · 공공누리 제1유형"),
    "ai": ("safe", "안전 · AI 생성 이미지"),
    "upload": ("check", "사용자 확인 · 직접 추가"),
    "direct": ("check", "사용자 확인 · 직접 추가"),
    "news": ("risk", "위험 · 기사 사진 (사용 허가 미확인)"),
}


def with_rights(item):
    """사진 후보에 이용 조건을 추가"""
    level, label = RIGHTS.get(item.get("provider"), ("check", "사용 조건 확인 필요"))
    return item | {"rights_level": level, "rights_label": label}


GONGU = "https://gongu.copyright.or.kr"
KOGL_TYPE1_URL = "https://www.kogl.or.kr/info/licenseType1.do"


def gongu_allowed(url):
    from urllib.robotparser import RobotFileParser
    raw, _, _ = fetch(GONGU + "/robots.txt", 200_000)
    parser = RobotFileParser()
    parser.parse(raw.decode("utf-8", "replace").splitlines())
    return parser.can_fetch("BlogResearchLab", url)


def parse_gongu_work(page, serial):
    """상세 화면에서 현재 저작물의 이용 조건만 읽기"""
    pairs = [(engine.clean(dt), dd) for dt, dd in re.findall(r"<dt>(.*?)</dt>\s*<dd>(.*?)</dd>", page, re.S)]
    terms = next((i for i, (label, _) in enumerate(pairs) if label == "이용조건"), None)
    if terms is None:
        return None
    license_ = re.search(r'img_license(\d+)\.png"\s+alt="([^"]+)"', pairs[terms][1])
    if not license_ or license_[1] != "01":
        return None  # 공공누리 제1유형(출처표시, 상업적 이용 가능)만 허용
    near = {}
    for label, value in reversed(pairs[:terms]):
        if label in {"저작물명", "저작(권)자", "출처"} and label not in near:
            near[label] = engine.clean(value)
        if len(near) == 3:
            break
    image = next((html.unescape(src) for src in re.findall(r'src="(/gongu/wrt/cmmn/wrtFileImageView\.do\?[^"]+)"', page)
                  if f"wrtSn={serial}&" in html.unescape(src)), None)
    if not near.get("저작물명") or not image:
        return None
    author = re.sub(r"\s*\(저작물.*$", "", near.get("저작(권)자", "")).strip()
    year = re.search(r"창작년도</dt>\s*<dd>\s*(\d{4})", page)
    credit = f"{near['저작물명']} · 저작(권)자 {author or '미상'} · 출처 {near.get('출처') or '공유마당'}" + (f" ({year[1]})" if year else "")
    return {"title": near["저작물명"][:180], "image_url": GONGU + image, "source_url": f"{GONGU}/gongu/wrt/wrt/view.do?wrtSn={serial}&menuNo=200023",
            "credit": credit[:300], "license": "공공누리 제1유형 (출처표시 · 상업적 이용 가능)", "license_url": KOGL_TYPE1_URL,
            "provider": "gongu", "reusable": True}


def search_gongu(query, limit=8):
    """공유마당에서 공공누리 제1유형 사진을 검색"""
    query = engine.clean(query)[:100]
    if not query:
        raise engine.PipelineError("사진 검색어를 입력하세요.")
    url = GONGU + "/gongu/search/search/list.do?" + urlencode({"kwd": query, "licenseCd": "01", "wrtFileTy": "02"})
    if not gongu_allowed(url):
        raise engine.PipelineError("공유마당의 자동 접근 규칙(robots.txt)이 검색을 허용하지 않습니다.")
    raw, _, _ = fetch(url, 2_500_000)
    serials = list(dict.fromkeys(re.findall(r"wrtSn=(\d+)", raw.decode("utf-8", "replace"))))[:limit]
    rows = []
    for serial in serials:
        try:
            page, _, _ = fetch(f"{GONGU}/gongu/wrt/wrt/view.do?wrtSn={serial}&menuNo=200023", 2_500_000)
        except engine.PipelineError:
            continue
        item = parse_gongu_work(page.decode("utf-8", "replace"), serial)
        if item:
            rows.append(with_rights(cache(item)))
    return {"images": rows, "notes": "공유마당에서 공공누리 제1유형으로 확인된 사진만 표시합니다. 출처는 글 아래에 자동으로 표기됩니다. 사진이 글 내용과 맞는지는 확인하세요."}


AI_NOTE = "AI 생성 이미지"
AI_PROMPT_SCHEMA = {"type": "OBJECT", "properties": {"prompt": {"type": "STRING"}, "caption": {"type": "STRING"}},
                    "required": ["prompt", "caption"]}


def ai_prompt(document, request=""):
    """입력한 문구를 그대로 이미지 생성에 전달"""
    if not isinstance(request, str):
        raise engine.PipelineError("이미지에 사용할 설명을 입력하세요.")
    prompt = request.strip() or str(document.get('keyword') or document['article']['title']).strip()
    if not prompt or len(prompt) > 2000:
        raise engine.PipelineError("이미지 설명은 1~2,000자로 입력하세요.")
    return prompt, prompt[:40]


def generate_ai(document, request="", method="local", image_model='gpt-image-2.5-flare'):
    """이미지 생성은 별도 프로세스에서 실행"""
    import subprocess, tempfile
    if method not in {'local', 'paid'}:
        raise engine.PipelineError('이미지 생성 방식을 확인하세요.')
    if method == 'paid':
        import image_models
        try:
            image_models.validate(image_model)
        except ValueError as exc:
            raise engine.PipelineError(str(exc)) from None
    env = os.environ.copy()
    if method == 'paid':
        key = (os.getenv('OPENAI_API_KEY') or engine.read_env(ROOT / '.env').get('OPENAI_API_KEY'))
        if not key:
            raise engine.PipelineError('유료 이미지 생성에는 쇼츠에서 사용하는 OpenAI API 키가 필요합니다.')
        env['OPENAI_API_KEY'] = key
    runtime = ROOT / ".shorts-venv" / "Scripts" / "python.exe"
    if not runtime.exists():
        raise engine.PipelineError("로컬 이미지 생성 환경이 없습니다. setup-shorts.ps1을 실행하세요.")
    prompt, caption = ai_prompt(document, request)
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "ai.png"
        try:
            command = [str(runtime), "-X", "utf8", str(ROOT / "ai_image_worker.py"), prompt, str(target)]
            if method == 'paid':
                command.extend(['paid', image_model])
            done = subprocess.run(command, env=env,
                                  cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            raise engine.PipelineError('AI 이미지 생성 시간이 초과됐습니다. 자동 재시도하지 않았습니다.') from None
        if done.returncode or not target.exists():
            raise engine.PipelineError('유료 이미지를 만들지 못했습니다. OpenAI API 연결·사용 한도·결제를 확인하세요. 자동 재시도하지 않았습니다.' if method == 'paid' else 'AI 이미지를 만들지 못했습니다. GPU와 로컬 모델 상태를 확인하세요.')
        raw = target.read_bytes()
    details = verify_image(raw)
    identifier = hashlib.sha256(raw).hexdigest()[:24]
    base = path(identifier)
    base.parent.mkdir(parents=True, exist_ok=True)
    item = {"id": identifier, "title": caption or document["keyword"] + " 이미지", "description": AI_NOTE,
            "source_url": "", "image_url": "", "credit": AI_NOTE + (' (OpenAI GPT Image · 유료 생성)' if method == 'paid' else ' (Stable Diffusion 1.5 · 로컬 생성)'),
            "license": "직접 생성한 이미지", "license_url": "", "provider": "ai", "reusable": True,
            "prompt": prompt, "generation_method": method,
            "generation_model": image_model if method == 'paid' else 'runwayml/stable-diffusion-v1-5', **details}
    base.with_suffix(".bin").write_bytes(raw)
    base.with_suffix(".json").write_text(json.dumps(item, ensure_ascii=False), encoding="utf-8")
    return {"images": [with_rights(item)], "notes": "입력한 설명으로 생성했습니다."}


class OpenGraph(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            item = dict(attrs)
            key = (item.get("property") or item.get("name") or "").lower()
            if key.startswith("og:") and item.get("content") and key not in self.values:
                self.values[key] = html.unescape(item["content"])


class ArticlePhotos(OpenGraph):
    """기사 본문과 대표 이미지에서 사진을 선택"""
    def __init__(self):
        super().__init__()
        self.stack = []
        self.photos = []
        self.active = 0
        self.excluded = 0

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        item = dict(attrs)
        marker = (item.get("id", "") + " " + item.get("class", "")).lower()
        starts = item.get("itemprop") == "articleBody" or any(word in marker.split() for word in
            ("articlebody", "article_body", "article_txt", "newsct_article", "article-body", "article_photo", "img_desc"))
        excluded = tag in {"aside", "nav", "script", "style"} or any(word in marker for word in
            ("advert", "related", "recommend", "banner", "avatar", "logo"))
        if tag == "img":
            if self.active and not self.excluded and not excluded:
                address = item.get("data-src") or item.get("data-original") or item.get("src")
                description = engine.clean(item.get("alt") or item.get("title", ""))[:180]
                icon = re.search(r"(?:/icons?/|(?:^|[/_-])(?:ico|icon|btn|button|logo|spacer|banner)(?=[/_.-]|$))", address or "", re.I)
                control = description.casefold() in {"이메일 보내기", "프린터", "pdf", "공유", "페이스북", "트위터", "카카오톡", "글자크기", "닫기"}
                if address and not address.startswith("data:") and not icon and not control and not (item.get("width", "").isdigit() and int(item["width"]) < 120):
                    self.photos.append({"url": address, "description": description})
            return
        if tag in {"br", "hr", "meta", "link", "input", "source"}: return
        self.stack.append((tag, starts, excluded))
        self.active += int(starts)
        self.excluded += int(excluded)

    def handle_endtag(self, tag):
        index = next((i for i in range(len(self.stack)-1, -1, -1) if self.stack[i][0] == tag), None)
        if index is None: return
        for _, starts, excluded in self.stack[index:]:
            self.active -= int(starts)
            self.excluded -= int(excluded)
        del self.stack[index:]


def news_images(document):
    images, errors = [], []
    def image_key(address):
        parsed = urlsplit(address)
        query = [(k, v) for k, v in parse_qsl(parsed.query) if k not in {"rnd", "t", "timestamp"} and not k.startswith("utm_")]
        return parsed._replace(query=urlencode(query), fragment="").geturl()
    for source in document["sources"][:6]:
        if source.get("type") not in {"news_article", "news_headline", "user_reference"}:
            continue
        try:
            raw, _, final_url = fetch(source["url"], 2_500_000)
            parser = ArticlePhotos()
            try: page = raw.decode("utf-8")
            except UnicodeDecodeError: page = raw.decode("cp949", errors="replace")
            parser.feed(page)
            photo = parser.values.get("og:image:secure_url") or parser.values.get("og:image")
            candidates = ([{"url": photo, "description": ""}] if photo else []) + parser.photos
            if not candidates: raise engine.PipelineError("기사 사진 없음")
            added = 0
            for candidate in candidates:
                if added >= 5 or len(images) >= 24: break
                try: photo = public_url(urljoin(final_url, candidate["url"]))
                except engine.PipelineError: continue
                previous = next((row for row in images if image_key(row["image_url"]) == image_key(photo)), None)
                if previous is not None:
                    if candidate["description"]: previous["description"] = candidate["description"]
                    continue
                item = cache({"title": candidate["description"] or engine.clean(parser.values.get("og:title") or source["title"])[:200],
                    "description": candidate["description"], "image_url": photo, "source_url": source["url"],
                    "article_title": source["title"], "credit": source.get("publisher") or urlsplit(source["url"]).hostname,
                    "license": "재사용 허가 미확인", "license_url": "", "provider": "news", "reusable": False})
                images.append(item); added += 1
        except engine.PipelineError:
            errors.append(engine.clean(source["title"])[:100])
    return {"images": [with_rights(item) for item in images], "unavailable": errors,
            "notes": "⚠ 기사 사진은 언론사·사진기자에게 저작권이 있습니다. 출처를 표시해도 허락 없이 쓰면 저작권 침해가 될 수 있으니, 가능하면 공공누리·AI 사진을 쓰세요."}


def image_signature(identifier):
    """픽셀 비교로 중복 사진 확인"""
    raw = path(identifier).with_suffix('.bin').read_bytes()
    with Image.open(io.BytesIO(raw)) as original:
        picture = ImageOps.exif_transpose(original).convert('RGB')
        w, h = picture.size
        exact = hashlib.sha256(f'{w}x{h}:'.encode() + picture.tobytes()).hexdigest()
        small = picture.resize((17, 16), Image.Resampling.LANCZOS)
        pixels = list(small.convert('L').getdata())
        bits = 0
        for y in range(16):
            for x in range(16):
                bits = (bits << 1) | (pixels[y*17+x] > pixels[y*17+x+1])
        return {'sha':exact, 'dhash':format(bits, '064x'), 'aspect':w/h,
                'color':ImageStat.Stat(small).mean, 'spread':max(pixels)-min(pixels)}


def same_image(left, right):
    if left['sha'] == right['sha']:
        return True
    if not left.get('dhash') or not right.get('dhash'):
        return False
    # 단색 그림끼리는 해시가 같을 수 있어서 픽셀도 확인
    return (min(left['spread'], right['spread']) >= 30
            and abs(left['aspect']/right['aspect']-1) < .03
            and max(abs(a-b) for a,b in zip(left['color'],right['color'])) <= 12
            and (int(left['dhash'],16)^int(right['dhash'],16)).bit_count() <= 8)


def validate_attachments(images, sections):
    if not isinstance(images, list) or len(images) > 8:
        raise engine.PipelineError("사진은 글당 8장까지 추가할 수 있습니다.")
    result, signatures = [], []
    for item in images:
        if not isinstance(item, dict) or type(item.get("after")) is not int or not -1 <= item["after"] < sections:
            raise engine.PipelineError("사진 위치를 확인하세요.")
        identifier = item.get("asset_id")
        info = metadata(identifier)
        source_selected = info.get("provider") == "news" and item.get("source_selected") is True
        if item.get("rights_confirmed") is not True and not source_selected:
            raise engine.PipelineError("사진 사용 권한을 확인하세요.")
        if not path(identifier).with_suffix(".bin").exists():
            raise engine.PipelineError("추가한 사진 파일이 없습니다.")
        caption, alt = item.get("caption", ""), item.get("alt", "")
        if not isinstance(caption, str) or len(caption) > 300 or not isinstance(alt, str) or len(alt) > 300:
            raise engine.PipelineError("사진 설명은 300자 이내로 입력하세요.")
        signature = image_signature(identifier)
        if any(same_image(signature, previous) for previous in signatures):
            continue
        signatures.append(signature)
        result.append({"role": item.get("role", "person" if item["after"] == -1 else "direct"), "relevance_confirmed": item.get("relevance_confirmed") is True, "asset_id": identifier, "after": item["after"], "caption": caption, "alt": alt or info["title"][:300], "rights_confirmed": item.get("rights_confirmed") is True, "source_selected": source_selected, "provider": info.get("provider", ""), "credit": info["credit"], "source_url": info["source_url"], "license": info["license"], "license_url": info.get("license_url", "")})
    return result
