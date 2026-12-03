"""쇼츠·블로그 통합 화면과 API"""
import json
import secrets
import io
import zipfile
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import engine
import workflow
import media
import naver_transfer
import autopilot
import keyword_search
import keyword_signals
import shorts_workflow
from urllib.parse import urlsplit, parse_qs

TOKEN = secrets.token_urlsafe(32)
ROOT = Path(__file__).resolve().parent


class StudioServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self, code, payload, mime="application/json; charset=utf-8", filename=None):
        body = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") not in {"127.0.0.1:8765", "localhost:8765"}:
            return self.send(403, {"error": "로컬 접근만 허용합니다."})
        if self.path == '/api/library':
            return self.send(200,workflow.library())
        if self.path in {"/", "/blog", "/shorts"}:
            page = (ROOT / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", TOKEN).replace("__STUDIO__", (ROOT / "studio-sections.html").read_text(encoding="utf-8"))
            return self.send(200, page.encode(), "text/html; charset=utf-8")
        if self.path in {"/app.js", "/style.css", "/studio.js", "/studio.css", "/shorts.js"}:
            mime = "text/javascript" if self.path.endswith(".js") else "text/css"
            return self.send(200, (ROOT / self.path[1:]).read_bytes(), mime + "; charset=utf-8")
        if self.path in {"/photos.js", "/image-pricing.js", "/autopilot.js", "/blog.css", "/post-template.css"}:
            mime = "text/javascript" if self.path.endswith(".js") else "text/css"
            return self.send(200, (ROOT / self.path[1:]).read_bytes(), mime + "; charset=utf-8")
        if self.path == "/naver.js":
            return self.send(200, (ROOT / "naver.js").read_bytes(), "text/javascript; charset=utf-8")
        if self.path.startswith("/naver-agent.zip?"):
            query = parse_qs(urlsplit(self.path).query)
            try:
                kit = naver_transfer.agent_kit(query.get("code", [""])[0], query.get("server", [""])[0])
            except engine.PipelineError as exc:
                return self.send(400, {"error": str(exc)})
            return self.send(200, kit, "application/zip", "naver-agent.zip")
        if self.path == "/api/naver/status":
            return self.send(200, naver_transfer.status())
        if self.path == "/api/autopilot":
            return self.send(200, autopilot.status())
        if self.path == "/api/signals/status":
            return self.send(200, keyword_signals.status())
        if self.path == "/api/shorts/status":
            return self.send(200, shorts_workflow.status())
        if self.path == "/api/shorts/projects":
            return self.send(200, {"projects": shorts_workflow.projects()})
        if self.path == "/api/shorts/trash":
            return self.send(200, {"projects": shorts_workflow.projects(deleted=True)})
        if self.path == "/api/shorts/jobs":
            return self.send(200, {"jobs": shorts_workflow.jobs()})
        if self.path.startswith("/api/shorts/project/"):
            try:
                return self.send(200, {"project": shorts_workflow.project(self.path.removeprefix("/api/shorts/project/"))})
            except engine.PipelineError as exc:
                return self.send(400, {"error": str(exc)})
        if self.path.startswith("/api/shorts/assets/"):
            return self.short_asset()
        if self.path.startswith("/media/"):
            try:
                raw, mime = media.asset(self.path.removeprefix("/media/"))
                return self.send(200, raw, mime)
            except engine.PipelineError as exc:
                return self.send(400, {"error": str(exc)})
        if self.path == "/api/history":
            return self.send(200, {"documents": workflow.history()})
        if self.path == "/api/jobs":
            return self.send(200, {"jobs": workflow.jobs()})
        if self.path.startswith("/api/preview/"):
            try:
                doc = workflow.document(self.path.removeprefix("/api/preview/"))
                return self.send(200, doc["html"].encode("utf-8"), "text/html; charset=utf-8")
            except engine.PipelineError as exc:
                return self.send(400, {"error": str(exc)})
        if self.path.startswith("/api/export/"):
            try:
                identifier, format_ = self.path.removeprefix("/api/export/").split("/")
                if format_ not in {"txt", "html", "json", "zip"}:
                    raise engine.PipelineError("파일 형식을 확인하세요.")
                doc = workflow.document(identifier)
                if format_ == "zip":
                    buffer = io.BytesIO()
                    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
                        bundle.writestr("blog-post.html", engine.render(doc, embed_media=True)[1])
                        bundle.writestr("blog-post.txt", doc["plain"])
                        bundle.writestr("photo-credits.json", json.dumps(doc.get("images", []), ensure_ascii=False, indent=2))
                        for index, photo in enumerate(doc.get("images", [])):
                            raw, mime = media.asset(photo["asset_id"])
                            extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[mime]
                            bundle.writestr(f"photos/{index+1:02d}.{extension}", raw)
                    return self.send(200, buffer.getvalue(), "application/zip", f"blog-{identifier}.zip")
                body = doc["plain"] if format_ == "txt" else engine.render(doc, embed_media=True)[1] if format_ == "html" else json.dumps(doc, ensure_ascii=False, indent=2)
                return self.send(200, body.encode("utf-8"), "application/octet-stream", f"blog-{identifier}.{format_}")
            except (engine.PipelineError, ValueError):
                return self.send(400, {"error": "글 번호와 파일 형식을 확인하세요."})
        if self.path.startswith("/api/document/"):
            try:
                return self.send(200, {"document": workflow.document(self.path.removeprefix("/api/document/"))})
            except engine.PipelineError as exc:
                return self.send(400, {"error": str(exc)})
        if self.path == "/api/latest":
            paths = list((ROOT / "output").glob("*/draft.json"))
            if not paths:
                return self.send(200, {"document": None})
            path = max(paths, key=lambda p: p.stat().st_mtime)
            document = workflow.document(path.parent.name)
            return self.send(200, {"document": document})
        if self.path == "/api/status":
            return self.send(200, engine.status() | {"publishing": "editor_transfer", "blog_id": "your_blog_id", "max_per_run": 3})
        if self.path == '/api/ai/status':
            return self.send(200, engine.status())
        return self.send(404, {"error": "페이지가 없습니다."})

    def short_asset(self):
        try:
            url = urlsplit(self.path)
            identifier, role = url.path.removeprefix('/api/shorts/assets/').split('/')
            path = shorts_workflow.asset(identifier, role)
            size = path.stat().st_size
            start, end, code = 0, size - 1, 200
            if self.headers.get('Range'):
                import re
                match = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers['Range'])
                if not match or not any(match.groups()):
                    raise ValueError()
                first, last = match.groups()
                start, end = (int(first), min(int(last) if last else end, end)) if first else (max(0, size - int(last)), end)
                if start > end or start >= size:
                    raise ValueError()
                code = 206
            self.send_response(code)
            self.send_header('Content-Type', {'.mp4': 'video/mp4', '.mp3': 'audio/mpeg', '.jpg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp'}[path.suffix])
            self.send_header('Content-Length', str(end - start + 1))
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            if code == 206:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            if parse_qs(url.query).get('download') == ['1']:
                self.send_header('Content-Disposition', f'attachment; filename="shorts-{identifier}-{role}{path.suffix}"')
            self.end_headers()
            with path.open('rb') as stream:
                stream.seek(start)
                remaining = end - start + 1
                while remaining:
                    chunk = stream.read(min(65536, remaining))
                    if not chunk: break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except engine.PipelineError as exc:
            self.send(400, {'error': str(exc)})
        except ValueError:
            self.send(416, {'error': '파일 범위를 확인하세요.'})
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):

        helper = self.path == "/api/naver/agent/poll"
        if (not helper and self.headers.get("X-Local-Token") != TOKEN) or self.headers.get("Host") not in {
                "127.0.0.1:8765", "localhost:8765"}:
            return self.send(403, {"error": "로컬 화면에서 실행하세요."})
        origin = self.headers.get("Origin")
        if origin and origin not in {"http://127.0.0.1:8765", "http://localhost:8765"}:
            return self.send(403, {"error": "다른 웹사이트에서 호출할 수 없습니다."})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= (12_000_000 if self.path in {"/api/media/upload", "/api/shorts/upload"} else 200000):
                return self.send(413, {"error": "요청 크기를 확인하세요."})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise engine.PipelineError("요청 형식이 잘못됐습니다.")
            if self.path == "/api/shorts/save":
                result = {"project": shorts_workflow.save(payload)}
            elif self.path == "/api/shorts/upload":
                result = {"project": shorts_workflow.upload(payload)}
            elif self.path == "/api/shorts/start":
                result = {"job": shorts_workflow.start(payload)}
            elif self.path == "/api/shorts/trash":
                result = {"project": shorts_workflow.set_deleted(payload, True)}
            elif self.path == "/api/shorts/restore":
                result = {"project": shorts_workflow.set_deleted(payload, False)}
            elif self.path == "/api/demo":
                result = engine.demo()
            elif self.path == "/api/discover":
                result = engine.discover(payload.get("seeds", []), window_minutes=payload.get("window_minutes", 180))
            elif self.path == "/api/signals/discover":
                result = keyword_signals.discover(payload.get("seeds", []), payload.get("window_minutes", 180), payload.get("providers"))
            elif self.path == "/api/signals/configure":
                result = keyword_signals.configure(payload)
            elif self.path == "/api/signals/sources":
                sources = keyword_signals.candidate_sources(payload.get("candidate", {}))
                result = {"sources": sources, "availability": engine.material_status(sources,allow_single=True)}
            elif self.path == "/api/signals/check-news":
                result = {"news_check": keyword_signals.check_news(payload.get("candidate", {}), payload.get("window_minutes", 180))}
            elif self.path == "/api/keywords/search":
                result = keyword_search.search(payload.get("keyword", ""), payload.get("window_minutes", 180))
            elif self.path == "/api/sources":
                result = {"sources": (engine.context_sources(payload.get("keyword", ""), payload.get("window_minutes", 1440), manual=True)
                                      if payload.get("origin") == "manual" else engine.context_sources(payload.get("keyword", "")))}
                result["availability"] = engine.material_status(result["sources"], allow_single=True)
            elif self.path == "/api/jobs/start":
                result = {"job": workflow.start(payload)}
            elif self.path == "/api/jobs/cancel":
                result = {"job": workflow.cancel(payload.get("id"))}
            elif self.path == "/api/document/preview":
                import copy, post_template
                doc = workflow.document(payload.get("id"))
                if payload.get("revision") != doc["revision"]: raise engine.PipelineError("최신 글을 다시 열어주세요.")
                article = copy.deepcopy(doc["article"])
                article.update(payload.get("article_fields", {}), title=payload.get("title", article["title"]), sections=payload.get("sections", article["sections"]))
                photos = media.validate_attachments(payload.get("images", doc.get("images", [])), len(article["sections"]))
                plan = post_template.plan(doc | {"article": article, "images": photos})
                result = {"fragment": post_template.fragment(plan), "plan": plan}
            elif self.path == "/api/document/edit":
                result = {"document": workflow.edit(payload.get("id"), payload)}
            elif self.path == "/api/document/review":
                result = {"document": workflow.review(payload.get("id"), payload)}
            elif self.path == '/api/library/empty-trash':
                result=workflow.empty_trash(payload)
            elif self.path == '/api/document/trash':
                result=workflow.trash_document(payload.get('id'),payload)
            elif self.path == '/api/document/restore':
                result=workflow.restore_document(payload.get('id'))
            elif self.path == '/api/document/publication':
                result = {'document':workflow.record_publication(payload.get('id'),payload)}
            elif self.path == "/api/document/queue":
                result = {"document": workflow.request_publication(payload.get("id"))}
            elif self.path == "/api/document/polish":
                result = {"document": workflow.polish(payload.get("id"), payload.get("revision"))}
            elif self.path == "/api/naver/connect":
                result = naver_transfer.connect()
            elif self.path == "/api/autopilot/start":
                result = autopilot.start(payload)
            elif self.path == "/api/autopilot/stop":
                result = autopilot.stop()
            elif self.path == "/api/naver/agent/poll":
                result = naver_transfer.agent_poll(payload)
            elif self.path == "/api/naver/agent/status":
                result = naver_transfer.agent_status(payload)
            elif self.path == "/api/naver/agent/command":
                result = naver_transfer.agent_command(payload)
            elif self.path == "/api/naver/transfer":
                result = {"transfer": naver_transfer.start(payload)}
            elif self.path == "/api/media/commons":
                result = media.search_commons(payload.get("query", ""))
            elif self.path == "/api/media/news":
                result = media.news_images(workflow.document(payload.get("id")))
            elif self.path == "/api/media/gongu":
                result = media.search_gongu(payload.get("query", ""))
            elif self.path == "/api/media/ai":
                result = media.generate_ai(workflow.document(payload.get("id")), payload.get("prompt", ""), payload.get('method', 'local'), payload.get('image_model', 'gpt-image-2.5-flare'))
            elif self.path == "/api/media/import":
                result = {"image": media.validate_attachments([media.import_candidate(payload.get("id"), payload.get("confirmed"))], 8)[0]}
            elif self.path == "/api/media/upload":
                result = {"image": media.validate_attachments([media.upload(payload)], 8)[0]}
            elif self.path == "/api/media/direct":
                result = {"image": media.validate_attachments([media.direct(payload)], 8)[0]}
            else:
                return self.send(404, {"error": "지원하지 않는 작업입니다."})
            self.send(200, result)
        except engine.PipelineError as exc:
            self.send(400, {"error": str(exc)})
        except (ValueError, TypeError, KeyError):
            self.send(400, {"error": "입력이나 API 응답 형식을 확인하세요."})
        except Exception:

            self.send(500, {"error": "작업 중 오류가 발생했습니다. API 설정과 출처를 확인하세요."})


if __name__ == "__main__":
    workflow.recover()
    naver_transfer.recover()
    autopilot.recover()
    shorts_workflow.recover()
    keyword_signals.start_collector()
    print("콘텐츠 스튜디오: http://127.0.0.1:8765", flush=True)
    print("쇼츠 제작 / 블로그 작성 선택 · 종료: Ctrl+C", flush=True)
    StudioServer(("127.0.0.1", 8765), Handler).serve_forever()
