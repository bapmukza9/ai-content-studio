"""미리보기와 네이버 편집기가 같은 문단 순서를 사용"""
import html
import re
from urllib.parse import urlsplit

VERSION = "information-v2"
CATEGORIES = ["연예·방송", "스포츠", "생활정보", "IT·테크", "경제·정책", "화제·이슈"]
STYLE = {"align": "left", "font_size": 16, "line_height": 1.8,
         "heading_size": 24, "caption_size": 11, "reference_size": 11}
CSS = """body{margin:0;background:#f5f6f7;color:#30363b;font-family:'Malgun Gothic',sans-serif}
.post-template{max-width:730px;margin:32px auto;padding:40px 34px;background:white;text-align:left;font-size:16px;line-height:1.8;word-break:keep-all;overflow-wrap:break-word}
.post-template h1{font-size:28px;line-height:1.45;color:#253a38;margin:0 0 30px;font-weight:700}
.post-template h2{font-size:24px;line-height:1.5;font-weight:700;margin:36px 0 16px;text-align:left;color:#253a38}
.post-template p{margin:0 0 20px;line-height:1.8;text-align:left}
.post-template figure{margin:24px 0 28px}.post-template img{display:block;max-width:100%;width:auto;height:auto;max-height:520px;object-fit:contain;margin:auto}
.post-template figcaption{font-size:11px;color:#777777;line-height:1.6;margin:8px 0 0;text-align:center}
.post-template blockquote{margin:26px 0 32px;padding:18px 22px;background:#f3f7f6;border-left:3px solid #6c9d93;text-align:left}
.post-template blockquote p{margin:0 0 7px}.post-template blockquote p:last-child{margin:0}
.post-template hr{border:0;border-top:1px solid #dde3e5;margin:34px 0 22px}
.post-template .post-references p{font-size:11px;line-height:1.8;color:#627079;margin:0 0 10px}
.post-template a{color:#486962;text-decoration:underline;text-underline-offset:3px}
@media(max-width:650px){.post-template{margin:0;padding:28px 20px}.post-template h1{font-size:25px}}
"""

def paragraphs(text):

    return [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", str(text)) if p.strip()]

def url(value):
    from engine import safe_url
    return safe_url(value)

def rich(text, emphasis=()):

    terms = [t for t in emphasis if isinstance(t, str) and 1 <= len(t) <= 24]
    if not terms:
        return html.escape(text)
    pattern = "(" + "|".join(re.escape(t) for t in sorted(set(terms), key=len, reverse=True)) + ")"
    return "".join("<b>" + html.escape(p) + "</b>" if p in terms else html.escape(p)
                   for p in re.split(pattern, text))

def paragraph(text, size=16, bold=False, emphasis=(), spacing=20, align="left", color=None, leading=1.8):
    content = rich(text, emphasis)
    if bold:
        content = "<b>" + html.escape(text) + "</b>"
    shade = f"color:{color};" if color else ""
    return f'<p style="font-family:Malgun Gothic;font-size:{size}px;text-align:{align};line-height:{leading};{shade}margin:0 0 {spacing}px">{content}</p>'

def caption(photo):
    description = re.sub(r"https?://\S+", "", photo.get("caption") or photo.get("alt", "자료사진")).strip()
    description = re.sub(r"(?:\s*[,，·/—-]\s*)?이번\s*방송\s*현장\s*아님", "", description)
    description = re.sub(r"\(\s*\)", "", description)
    # 예전 캡션에 들어 있던 출처도 글 맨 아래로 수집
    for suffix in (photo.get("license", ""), "Wikimedia Commons", photo.get("credit", "")):
        if suffix and description.endswith(suffix):
            description = description[:-len(suffix)].rstrip(" /·—-\n")
    return re.sub(r"\s+", " ", description).strip()

def selected_images(doc):
    photos = doc.get("images", [])
    if doc.get("template_version") != VERSION:
        return photos
    priority = {"direct": 0, "person": 1, "place": 2}
    eligible = [p for p in photos if (p.get("rights_confirmed") is True
                or (p.get("provider") == "news" and p.get("source_selected") is True))
                and p.get("relevance_confirmed") is True and p.get("role") in priority]


    eligible = list({p["asset_id"]: p for p in eligible}.values())[:8]
    if not eligible: return []
    hero = next((p for p in eligible if p.get("after") == -1), None)
    if hero is None: hero = min(eligible, key=lambda p: priority[p["role"]])
    result = [dict(hero, after=-1)]
    section_count = max(1, len(doc["article"]["sections"]))
    for p in eligible:
        if p["asset_id"] == hero["asset_id"]: continue
        after = p.get("after", -1)
        if after == -1: after = (len(result)-1) % section_count
        result.append(dict(p, after=after))
    return result

def plan(doc):
    a = doc["article"]
    blocks = []
    raw_emphasis = a.get("emphasis", [])
    emphasis = raw_emphasis[:8] if isinstance(raw_emphasis, list) else []
    def text(value, role="body", size=16):
        if not value or not str(value).strip(): return
        parts = paragraphs(value)
        blocks.append({"kind": "text", "role": role, "text": "\n\n".join(parts),
                       "html": "".join(paragraph(p, size, emphasis=emphasis if size == 16 else ()) for p in parts),
                       "style": STYLE | {"font_size": size}})
    images = selected_images(doc)
    def photos(after):
        for p in images:
            if p.get("after") == after:
                cap = caption(p)
                blocks.append({"kind": "image", "role": "hero" if after == -1 else "related",
                               "photo": p, "caption": cap, "caption_html": paragraph(cap, 11, align="center", color="#777777", leading=1.6),
                               "style": STYLE | {"font_size": 11, "align": "center", "line_height": 1.6, "color": "#777777", "image_align": "center", "image_max_height": 520}})
    photos(-1)
    text(a.get("intro", ""), "intro")
    summary = a.get("summary", [])
    if summary:
        lines = ["핵심만 보면"] + ["• " + item["text"] for item in summary]
        blocks.append({"kind": "quote", "role": "summary", "text": "\n".join(lines),
                       "html": paragraph(lines[0], 16, bold=True, spacing=8) + "".join(paragraph(s, 16, emphasis=emphasis, spacing=7) for s in lines[1:]),
                       "style": STYLE})
    for i, s in enumerate(a["sections"]):
        blocks.append({"kind": "text", "role": "heading", "text": s["heading"],
                       "html": paragraph(s["heading"], 24, bold=True), "style": STYLE | {"font_size": 24}})
        text(s["text"])
        photos(i)
    text(a.get("conclusion", ""), "ending")
    blocks.append({"kind": "divider", "role": "divider", "text": "", "html": "<hr>"})
    refs, visible = [paragraph("참고 자료 / 출처", 11, bold=True)], ["참고 자료 / 출처"]
    if doc.get("content_mode") == "headlines":
        note = "기사 원문이나 공식 발표 전문을 확인한 결과는 아닙니다. 연결된 기사 제목만 확인한 이전 초안입니다."
        refs.append(paragraph(note, 11)); visible.append(note)
    for s in doc.get("sources", []):
        title = s["title"]
        if s.get("publisher") and title.endswith(" - " + s["publisher"]): title = title[:-len(" - " + s["publisher"])]
        label = (s.get("publisher") + " — " if s.get("publisher") else "") + "「" + title + "」"
        refs.append('<p style="font-size:11px;text-align:left;line-height:1.8">' + '<a href="' + html.escape(url(s["url"]), quote=True) + '">' + html.escape(label) + '</a></p>')
        visible.append(label)
    if images:
        refs.append(paragraph("사진 출처", 11, bold=True)); visible.append("사진 출처")
    # 글에 보이는 사진 순서대로 출처 번호를 추가
    ordered = [b["photo"] for b in blocks if b["kind"] == "image"]
    for number, p in enumerate(ordered, 1):
        label = f"사진 {number} — " + (p.get("credit") or "사진 제공자")
        if p.get("provider") != "news" or p.get("rights_confirmed"):
            label += " · " + p.get("license", "")
        refs.append('<p style="font-size:11px;text-align:left;line-height:1.8">' + html.escape(label) + (' · <a href="' + html.escape(url(p["source_url"]), quote=True) + '">사진 원본</a>' if p.get("source_url") else '') + (' · <a href="' + html.escape(url(p["license_url"]), quote=True) + '">이용 조건</a>' if p.get("license_url") else '') + ' · 내용 편집 없음</p>')
        visible.append(label + (" · 사진 원본" if p.get("source_url") else "")
                       + (" · 이용 조건" if p.get("license_url") else "") + " · 내용 편집 없음")
    if doc.get("license_note"):
        refs.append(paragraph(doc["license_note"], 11) + '<a href="https://creativecommons.org/licenses/by-sa/4.0/">본문 이용 조건</a>')
        visible.append(doc["license_note"])
    links = [url(s["url"]) for s in doc.get("sources", [])]
    for p in images:
        links.extend(url(p[key]) for key in ("source_url", "license_url") if p.get(key))
    if doc.get("license_note"): links.append("https://creativecommons.org/licenses/by-sa/4.0/")
    blocks.append({"kind": "text", "role": "references", "text": "\n".join(visible), "html": "".join(refs), "links": links, "style": STYLE | {"font_size": 11}})
    # 편집기에서 CSS 여백이 사라져 빈 문단으로 간격을 둔다
    for b in blocks:
        b["editor_layout"] = {"gap_before": 0 if b["role"] in {"references", "summary"} else 1,
                              "gap_after": 1 if b["kind"] == "image" else 0,
                              "paragraph_gap": 0 if b["role"] in {"references", "summary"} else 1}
    return {"version": VERSION, "title": a["title"], "category": a.get("category", "화제·이슈"),
            "tags": a.get("tags", []), "blocks": blocks, "image_count": len(images), "style": STYLE}

def fragment(post, embed_media=False):
    out = ['<h1>' + html.escape(post["title"]) + '</h1>']
    for b in post["blocks"]:
        if b["kind"] == "image":
            p = b["photo"]
            src = "/media/" + p["asset_id"]
            if embed_media:
                import media, base64
                raw, mime = media.asset(p["asset_id"])
                src = "data:" + mime + ";base64," + base64.b64encode(raw).decode("ascii")
            out.append('<figure><img src="' + src + '" alt="' + html.escape(p.get("alt", ""), quote=True) + '"><figcaption>' + html.escape(b["caption"]) + '</figcaption></figure>')
        elif b["kind"] == "quote": out.append('<blockquote>' + b["html"] + '</blockquote>')
        elif b.get("role") == "heading": out.append('<h2>' + html.escape(b["text"]) + '</h2>')
        elif b.get("role") == "references": out.append('<div class="post-references">' + b["html"] + '</div>')
        else: out.append(b["html"])
    return "".join(out)

def render(doc, embed_media=False):
    post = plan(doc)
    plain = [post["title"], ""]
    for b in post["blocks"]:
        plain.extend(["[사진] " + b["caption"] if b["kind"] == "image" else b["text"], ""])

    plain.extend([s["url"] for s in doc.get("sources", [])])
    for p in selected_images(doc): plain.extend([p.get("source_url", ""), p.get("license_url", "")])
    if doc.get("license_note"): plain.append("https://creativecommons.org/licenses/by-sa/4.0/")
    page = '<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>' + html.escape(post["title"]) + '</title><style>' + CSS + '</style><body><article class="post-template">' + fragment(post, embed_media) + '</article></body></html>'
    return "\n".join(plain), page
