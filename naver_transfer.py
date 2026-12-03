"""글과 사진을 전용 크롬 편집기로 옮긴다"""
import copy
import html
import json
import os
import re
import subprocess
import threading
import time
import uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import engine
import media
import workflow

ROOT = engine.ROOT
BLOG_ID = "your_blog_id"
import shutil
NODE = shutil.which("node")
LOCK = threading.RLock()
POOL = ThreadPoolExecutor(max_workers=1)
ACTIVE = {"queued", "running"}
BRIDGE = None
BROWSER = "closed"


def jobs():
    with LOCK:
        return sorted([json.loads(p.read_text(encoding="utf-8")) for p in (ROOT / "transfers").glob("*/job.json")],
                      key=lambda j: j["created_at"], reverse=True)


def status():
    rows = jobs()
    return {"available": bool(NODE), "browser": BROWSER,
            "blog_id": BLOG_ID, "active": next((j for j in rows if j["state"] in ACTIVE), None),
            "latest": rows[0] if rows else None, "publishes": False,
            "login_storage": "memory_only"}


def update(identifier, **changes):
    with LOCK:
        target = ROOT / "transfers" / identifier / "job.json"
        job = json.loads(target.read_text(encoding="utf-8"))
        job.update(changes, updated_at=workflow.now())
        workflow.write(target, job)
        return job


def recover():
    for job in jobs():
        if job["state"] in ACTIVE:
            update(job["id"], state="interrupted", stage="서버 재시작으로 중단",
                   error="자동 재전송하지 않았습니다. 열려 있던 네이버 편집기를 확인하세요.")


def prepare(doc, target):
    """미리보기와 같은 순서로 편집기에 보낼 내용을 준비"""
    import post_template
    validated = media.validate_attachments(doc.get("images", []), len(doc["article"]["sections"]))
    post = post_template.plan(doc | {"images": validated})
    target.mkdir(parents=True, exist_ok=True)
    blocks = copy.deepcopy(post["blocks"])
    index = 0
    for block in blocks:
        if block["kind"] != "image": continue
        index += 1
        raw, mime = media.asset(block["photo"]["asset_id"])
        extension = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}[mime]
        path = target / f"photo-{index:02d}.{extension}"
        path.write_bytes(raw)
        block["path"] = str(path.resolve())
    manifest = post | {"blog_id": BLOG_ID, "document_id": doc["id"], "revision": doc["revision"],
                       "blocks": blocks, "screenshot": str((target / "editor.png").resolve())}
    workflow.write(target / "manifest.json", manifest)
    return manifest


class Bridge:
    def __init__(self):
        self.process = subprocess.Popen([NODE, str(ROOT / "naver_bridge.mjs")],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.guard = threading.Lock()

    def call(self, command, payload=None, progress=None):
        with self.guard:
            if self.process.poll() is not None:
                raise engine.PipelineError("네이버 연결이 종료됐습니다. 전용 Chrome 연결을 다시 열어주세요.")
            self.process.stdin.write(json.dumps({"command": command, "payload": payload or {}}, ensure_ascii=False) + "\n")
            self.process.stdin.flush()
            for line in self.process.stdout:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if message.get("type") == "progress":
                    if progress:
                        progress(message)
                elif message.get("type") == "result":
                    return message["result"]
                elif message.get("type") == "error":
                    raise engine.PipelineError(message.get("error", "입력을 중단했습니다. Chrome 편집기를 확인하세요."))
            raise engine.PipelineError("네이버 연결이 끊겼습니다. 부분 입력된 Chrome 편집기를 확인하세요.")


def bridge():
    global BRIDGE
    with LOCK:
        if BRIDGE is None or BRIDGE.process.poll() is not None:
            if not status()["available"]:
                raise engine.PipelineError("동봉 Node 런타임을 찾을 수 없습니다.")
            BRIDGE = Bridge()
        return BRIDGE


def connect():
    global BROWSER
    with LOCK:
        if any(j["state"] in ACTIVE for j in jobs()):
            raise engine.PipelineError("글을 옮기는 중입니다. 완료 후 연결을 확인하세요.")
    result = bridge().call("open", {"blog_id": BLOG_ID})
    BROWSER = result["browser"]
    checked = result.get("checked_transfer_id")
    verified = result.get("verification_result", {})
    if checked and verified.get("verification", {}).get("content") is True:
        job = next((j for j in jobs() if j["id"] == checked and j["state"] in {"failed", "ready_with_warnings"}), None)
        if job:
            record_result(checked, workflow.document(job["document_id"]), verified, expected_revision=job["revision"])
    return result


def record_result(identifier, doc, result, expected_revision=None):
    revision = doc["revision"] if expected_revision is None else expected_revision
    state = "ready" if workflow.document(doc["id"])["revision"] == revision else "ready_older_revision"
    warnings = result.get("warnings", [])
    if state == "ready" and warnings:
        state = "ready_with_warnings"
    stage = "입력 완료 · 이전 수정본" if state == "ready_older_revision" else "글·사진 입력 완료 · 서식/링크 확인 필요" if warnings else "네이버 편집기 입력 완료"
    return update(identifier, state=state, stage=stage, error="",
                  images_done=result["images_done"], blocks_done=result["blocks_done"], editor_url=result["editor_url"],
                  category=result.get("category"), tags=result.get("tags", []), metadata_status=result.get("metadata_status"),
                  warnings=warnings, verification=result.get("verification", {}),
                  note="Chrome 편집기에서 확인하세요. 발행 버튼은 직접 눌러야 합니다.")


def start(payload):
    with LOCK:
        if any(j["state"] in ACTIVE for j in jobs()):
            raise engine.PipelineError("이미 글과 사진을 옮기는 중입니다.")
        doc = workflow.document(payload.get("id"))
        if type(payload.get("revision")) is not int or payload["revision"] != doc["revision"]:
            raise engine.PipelineError("다른 화면에서 수정됐습니다. 최신 글을 다시 열어주세요.")
        if doc.get("mode") == "demo":
            raise engine.PipelineError("실제 저장된 초안을 선택하세요.")
        identifier = uuid.uuid4().hex[:16]
        job = {"id": identifier, "document_id": doc["id"], "revision": doc["revision"],
               "title": doc["article"]["title"], "created_at": workflow.now(), "state": "queued",
               "stage": "사진 파일과 본문 준비", "images_done": 0, "images_total": len(doc.get("images", [])),
               "blocks_done": 0, "error": "", "editor_url": "", "published": False}
        workflow.write(ROOT / "transfers" / identifier / "job.json", job)
        POOL.submit(run, identifier, copy.deepcopy(doc))
        return job


def run(identifier, doc):
    global BROWSER
    try:
        update(identifier, state="running")
        manifest = prepare(doc, ROOT / "transfers" / identifier)
        # 편집기에 입력하기 전에 초안이 바뀌었는지 확인
        if workflow.document(doc["id"])["revision"] != doc["revision"]:
            raise engine.PipelineError("준비 중 글이 수정됐습니다. 최신 글로 다시 실행하세요.")
        def progress(message):
            update(identifier, stage=message.get("stage", "입력 중"),
                   images_done=message.get("images_done", 0), blocks_done=message.get("blocks_done", 0))
        result = bridge().call("prepare", manifest, progress)
        BROWSER = "connected"
        record_result(identifier, doc, result)
    except engine.PipelineError as exc:
        if "네이버에 직접 로그인" in str(exc):
            BROWSER = "login_required"
        waiting = "작성 중인 글 안내" in str(exc) or "기존 글이 있어" in str(exc)
        update(identifier, state="waiting_user" if waiting else "failed",
               stage="Chrome에서 기존 글 확인 필요" if waiting else "옮기기 중단", error=str(exc))
    except Exception:
        update(identifier, state="failed", stage="옮기기 중단",
               error="입력을 완료하지 못했습니다. 전용 Chrome에 부분 입력된 글이 있는지 확인하세요. 자동 재시도하지 않습니다.")


def publish(transfer_id, visibility):
    """자동 실행으로 옮긴 글 발행"""
    job = next((j for j in jobs() if j["id"] == transfer_id), None)
    if not job or not job["state"].startswith("ready"):
        raise engine.PipelineError("네이버 편집기 입력이 끝난 글만 발행할 수 있습니다.")
    if visibility not in {"private", "public"}:
        raise engine.PipelineError("공개 범위를 확인하세요.")
    with LOCK:
        if any(j["state"] in ACTIVE for j in jobs()):
            raise engine.PipelineError("다른 옮기기 작업이 진행 중입니다.")
    result = bridge().call("publish", {"blog_id": BLOG_ID, "title": job["title"], "visibility": visibility,
                                       "screenshot": str((ROOT / "transfers" / transfer_id / "published.png").resolve())})
    update(transfer_id, published=True, published_url=result["url"], visibility=visibility,
           stage="네이버 발행 완료 · " + ("비공개" if visibility == "private" else "공개"))
    return result


def package(payload):
    """입력 도우미에 보낼 글과 사진 묶음"""
    import base64
    import tempfile
    doc = workflow.document(payload.get("id"))
    if type(payload.get("revision")) is not int or payload["revision"] != doc["revision"]:
        raise engine.PipelineError("다른 화면에서 수정됐습니다. 최신 글을 다시 열어주세요.")
    if doc.get("mode") == "demo":
        raise engine.PipelineError("실제 저장된 초안을 선택하세요.")
    with tempfile.TemporaryDirectory() as folder:
        manifest = prepare(doc, Path(folder))
        for block in manifest["blocks"]:
            if block["kind"] == "image":
                photo = Path(block.pop("path"))
                block["data"] = base64.b64encode(photo.read_bytes()).decode("ascii")
                block["extension"] = photo.suffix[1:]
    manifest.pop("screenshot", None)
    return {"manifest": manifest}


AGENT_FILES = ("naver_local_agent.mjs", "naver_editor.mjs")
AGENT_PACKAGE = {"name": "naver-local-agent", "private": True, "type": "module",
                 "dependencies": {"playwright-core": "1.62.1"}}
AGENT_SETUP = r"""@echo off
chcp 65001 >nul
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 (
  echo [필요] Node.js가 없습니다. https://nodejs.org 에서 LTS 버전을 설치한 뒤 이 파일을 다시 실행하세요.
  echo        또는 명령 프롬프트에서: winget install -e --id OpenJS.NodeJS.LTS
  pause
  exit /b 1
)
if not exist node_modules\playwright-core (
  echo 처음 실행: 입력 도우미 라이브러리 설치 중...
  call npm install --omit=dev --no-audit --no-fund
  if errorlevel 1 ( echo 설치에 실패했습니다. 인터넷 연결을 확인하세요. & pause & exit /b 1 )
)
echo.
node naver_local_agent.mjs
pause
"""
AGENT_README = """네이버 입력 도우미 (노트북용)

외부 주소(example.invalid:8501)로 콘텐츠 스튜디오를 쓸 때, 네이버 편집기 입력을
서버 컴퓨터가 아니라 '이 컴퓨터'의 Chrome에서 하도록 해 주는 프로그램입니다.

필요한 것: Google Chrome, Node.js(LTS)
1. 압축을 풀고 '입력 도우미 실행.cmd'를 더블클릭합니다. 처음 한 번은 설치에 1~2분 걸립니다.
2. 검은 창에 '네이버 입력 도우미 실행 중'이 보이면 창을 열어 둡니다.
3. 콘텐츠 스튜디오에서 '① 전용 Chrome 열기·로그인' → 이 컴퓨터에 열린 Chrome에서 네이버 로그인
   → '② 글·사진 옮기기'를 누릅니다. 발행 버튼은 직접 누릅니다.

- 도우미는 포트를 열지 않고, 스튜디오 서버에 1.5초마다 '할 일'을 물어봅니다.
- agent.json의 연결 코드는 이 도우미를 내려받은 브라우저 전용입니다. 다른 사람과 공유하지 마세요.
  다른 브라우저(또는 시크릿 창)에서 쓰려면 그 화면에서 도우미를 다시 내려받으세요.
- 비밀번호는 저장하지 않습니다. 로그인은 전용 Chrome이 켜져 있는 동안만 유지됩니다.
"""


AGENT_SERVERS = {"http://127.0.0.1:8501",
                 "http://localhost:8501", "http://127.0.0.1:8765", "http://localhost:8765"}
AGENT_CODE = re.compile(r"[0-9a-f]{32}")
AGENT_ONLINE_SECONDS = 15
AGENTS = {}
AGENTS_LOCK = threading.Lock()


def _mailbox(code):

    if not isinstance(code, str) or not AGENT_CODE.fullmatch(code):
        raise engine.PipelineError("입력 도우미 연결 코드를 확인하세요. 도우미를 다시 내려받으세요.")
    box = AGENTS.get(code)
    if box is None:
        if len(AGENTS) >= 50:
            AGENTS.pop(min(AGENTS, key=lambda key: AGENTS[key]["touched"]))
        box = AGENTS[code] = {"seen": 0.0, "touched": 0.0, "state": {}, "commands": [], "results": {}}
    box["touched"] = time.time()
    return box


def agent_status(payload):
    """연결된 도우미의 상태를 확인"""
    with AGENTS_LOCK:
        box = _mailbox(payload.get("code"))
        state = box["state"]
        return {"agent": time.time() - box["seen"] < AGENT_ONLINE_SECONDS, "browser": state.get("browser", "closed"),
                "active": state.get("active"), "latest": state.get("latest"), "results": dict(box["results"]),
                "pending": [item["id"] for item in box["commands"]], "publishes": False}


def agent_command(payload):
    """해당 브라우저와 짝을 맞춘 도우미에 작업을 등록"""
    command = payload.get("command")
    if command not in {"open", "transfer"}:
        raise engine.PipelineError("지원하지 않는 작업입니다.")
    item = {"id": uuid.uuid4().hex, "command": command}
    if command == "transfer":
        item["package"] = package(payload)
    with AGENTS_LOCK:
        box = _mailbox(payload.get("code"))
        if time.time() - box["seen"] >= AGENT_ONLINE_SECONDS:
            raise engine.PipelineError("이 컴퓨터의 입력 도우미가 연결되지 않았습니다. '입력 도우미 실행.cmd' 창이 열려 있는지 확인하세요.")
        if any(queued["command"] == command for queued in box["commands"]):
            raise engine.PipelineError("같은 요청이 이미 입력 도우미에 전달되는 중입니다.")
        box["commands"].append(item)
    return {"command": item["id"]}


def agent_poll(payload):
    """도우미가 지난 작업 결과를 보내고 다음 작업을 수신"""
    raw_state = payload.get("state")
    raw_results = payload.get("results")
    if not isinstance(raw_state, dict) or not isinstance(raw_results, dict):
        raise engine.PipelineError("요청 형식이 잘못됐습니다.")
    state = {key: raw_state.get(key) for key in ("browser", "active", "latest")}
    if not isinstance(state["browser"], str) or not all(state[key] is None or isinstance(state[key], dict) for key in ("active", "latest")):
        raise engine.PipelineError("요청 형식이 잘못됐습니다.")
    with AGENTS_LOCK:
        box = _mailbox(payload.get("code"))
        box["seen"] = time.time()
        box["state"] = state
        for key, value in list(raw_results.items())[:10]:
            if isinstance(key, str) and isinstance(value, dict):
                box["results"][key[:64]] = {"ok": value.get("ok") is True, "note": str(value.get("note", ""))[:300],
                                            "error": str(value.get("error", ""))[:300]}
        while len(box["results"]) > 20:
            box["results"].pop(next(iter(box["results"])))
        commands, box["commands"] = box["commands"], []
    return {"commands": commands}


def agent_kit(code, server):
    """현재 편집기 코드와 연결 번호로 설치 파일을 묶기"""
    import io
    import zipfile
    if not isinstance(code, str) or not AGENT_CODE.fullmatch(code) or server not in AGENT_SERVERS:
        raise engine.PipelineError("입력 도우미 내려받기 주소가 올바르지 않습니다. 화면을 새로고침하세요.")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as kit:
        for name in AGENT_FILES:
            kit.write(ROOT / name, "naver-agent/" + name)
        kit.writestr("naver-agent/agent.json", json.dumps({"server": server, "code": code}, indent=1))
        kit.writestr("naver-agent/package.json", json.dumps(AGENT_PACKAGE, indent=2))
        kit.writestr("naver-agent/입력 도우미 실행.cmd", AGENT_SETUP.replace("\n", "\r\n").encode("utf-8"))
        kit.writestr("naver-agent/사용법.txt", AGENT_README.replace("\n", "\r\n").encode("utf-8"))
    return buffer.getvalue()
