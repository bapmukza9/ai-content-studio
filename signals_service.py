"""편집기 연결을 유지한 채 키워드 수집을 따로 실행"""
import hmac
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen

import engine
import keyword_signals
import workflow

ORIGINS = {"http://127.0.0.1:8765", "http://localhost:8765"}


def primary_token():
    with urlopen("http://127.0.0.1:8765/blog", timeout=3) as response:
        page = response.read(300000).decode("utf-8")
    match = re.search(r'<meta name="local-token" content="([A-Za-z0-9_-]+)">', page)
    if not match:
        raise RuntimeError("Local session unavailable")
    return match[1]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def allowed(self):
        return (self.headers.get("Host") in {"127.0.0.1:8766", "localhost:8766"}
                and self.headers.get("Origin") in ORIGINS)

    def send(self, code, payload):
        raw = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.allowed():
            self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Local-Token")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self):
        self.send(200 if self.allowed() else 403, {})

    def do_GET(self):
        if not self.allowed():
            return self.send(403, {"error": "로컬 화면에서 실행하세요."})
        if self.path == '/api/library':
            return self.send(200,workflow.library())
        if self.path == '/api/ai/status':
            return self.send(200,engine.status())
        if self.path == "/api/signals/status":
            return self.send(200, keyword_signals.status() | {"companion": True})
        return self.send(404, {"error": "지원하지 않는 작업입니다."})

    def do_POST(self):
        if not self.allowed():
            return self.send(403, {"error": "다른 웹사이트에서 호출할 수 없습니다."})
        try:
            if not hmac.compare_digest(self.headers.get("X-Local-Token", ""), primary_token()):
                return self.send(403, {"error": "화면을 새로고침하세요."})
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 200000:
                return self.send(413, {"error": "요청 크기를 확인하세요."})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise engine.PipelineError("입력 형식을 확인하세요.")
            if self.path == "/api/signals/discover":
                result = keyword_signals.discover(payload.get("seeds", []), payload.get("window_minutes", 180), payload.get("providers"))
            elif self.path == "/api/signals/configure":
                result = keyword_signals.configure(payload)
            elif self.path == "/api/signals/sources":
                sources = keyword_signals.candidate_sources(payload.get("candidate", {}))
                result = {"sources": sources, "availability": engine.material_status(sources,allow_single=True)}
            elif self.path == "/api/signals/check-news":
                result = {"news_check": keyword_signals.check_news(payload.get("candidate", {}), payload.get("window_minutes", 180))}
            elif self.path == "/api/jobs/start" and (payload.get("discovery_mode") == "multi" or payload.get("candidate", {}).get("origin") == "multi"):
                result = {"job": workflow.start(payload)}
            elif self.path == '/api/library/empty-trash':
                result=workflow.empty_trash(payload)
            elif self.path == '/api/document/trash':
                result=workflow.trash_document(payload.get('id'),payload)
            elif self.path == '/api/document/restore':
                result=workflow.restore_document(payload.get('id'))
            elif self.path == '/api/document/publication':
                result = {'document':workflow.record_publication(payload.get('id'),payload)}
            elif self.path in {"/api/document/edit", "/api/document/polish"}:
                document = workflow.document(payload.get('id'))
                if document.get('source_scope') != 'single_article':
                    raise engine.PipelineError('이 글은 기본 서버에서 수정하세요.')
                result = {'document': workflow.edit(payload['id'], payload) if self.path.endswith('/edit') else workflow.polish(payload['id'],payload.get('revision'))}
            else:
                return self.send(404, {"error": "지원하지 않는 작업입니다."})
            self.send(200, result)
        except engine.PipelineError as exc:
            self.send(400, {"error": str(exc)})
        except (ValueError, KeyError, TypeError):
            self.send(400, {"error": "입력 형식을 확인하세요."})
        except Exception:
            self.send(500, {"error": "연결이나 수집 상태를 확인하고 다시 시도하세요."})


def retire_when_native(server):
    misses = 0
    while not keyword_signals.STOP.wait(15):

        if any(j["state"] in workflow.ACTIVE for j in workflow.jobs()):
            continue
        try:
            with urlopen("http://127.0.0.1:8765/api/signals/status", timeout=3) as response:
                native = json.loads(response.read())
            if native.get("version", 0) >= 3:
                break
        except HTTPError as exc:
            if exc.code == 404:
                misses = 0
                continue
        except Exception:
            misses += 1
            if misses < 4:
                continue
        break
    keyword_signals.STOP.set()
    server.shutdown()


if __name__ == "__main__":
    primary_token()
    server = ThreadingHTTPServer(("127.0.0.1", 8766), Handler)
    keyword_signals.start_collector()
    threading.Thread(target=retire_when_native, args=(server,), daemon=True).start()
    print("최근 화제 수집 연결 준비 완료", flush=True)
    server.serve_forever()
