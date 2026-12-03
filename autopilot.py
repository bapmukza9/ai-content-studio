"""키워드 수집부터 발행까지 한 회차씩 진행"""
import json
import math
import threading
import time
from datetime import datetime, timedelta

import engine
import media
import naver_transfer
import workflow

ROOT = engine.ROOT
STATE_FILE = ROOT / "autopilot.json"
INTERVALS = {30: "30분", 1: "1분 (테스트용)"}
VISIBILITIES = {"public": "전체공개"}
PHOTO_SOURCES = {"news": "관련 기사 사진", "reusable": "공공누리·CC 사진"}
MAX_PHOTOS = 3
JOB_TIMEOUT = 20 * 60
TRANSFER_TIMEOUT = 15 * 60
LOCK = threading.RLock()
WAKE = threading.Event()
THREAD = None


class StepError(Exception):
    def __init__(self, step, reason):
        super().__init__(f"{step} 단계 실패: {reason}")
        self.step, self.reason = step, reason


class QuotaWait(StepError):
    def __init__(self, seconds, provider, quota_type=None):
        super().__init__('AI 사용 한도 대기', provider + ' 사용 한도 대기')
        self.seconds, self.provider = seconds, provider
        self.quota_type = quota_type


def _load():
    try:
        saved = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        saved = {}
    # 다시 시작할 때 지난 비공개 설정이 따라오지 방지
    return {"running": False, "visibility": "public", "photo_source": saved.get("photo_source", "news"), "phase": "꺼짐",
            "next_run_at": None, "stop_requested": False, "interval_minutes": saved.get("interval_minutes", 30), "stopped_reason": saved.get("stopped_reason"),
            "pending": saved.get("pending"), "log": saved.get("log", [])[-50:]}


STATE = _load()


def _save():
    workflow.write(STATE_FILE, {key: STATE[key] for key in ("visibility", "photo_source", "interval_minutes", "stopped_reason", "pending", "log")})


def _set(**changes):
    with LOCK:
        STATE.update(changes)
        _save()


def _log(result, message, **extra):
    with LOCK:
        STATE["log"] = (STATE["log"] + [{"at": workflow.now(), "result": result, "message": message, **extra}])[-50:]
        _save()


def status():
    import groq_quota
    with LOCK:
        return {**{k: STATE[k] for k in ("running", "visibility", "photo_source", "interval_minutes", "phase", "next_run_at", "stop_requested",
                                          "stopped_reason", "pending")},
                "log": list(reversed(STATE["log"])), "intervals": INTERVALS,
                "visibilities": VISIBILITIES, "photo_sources": PHOTO_SOURCES, "publishes": True,
                "effective_interval_seconds": STATE.get('effective_interval_seconds', STATE['interval_minutes'] * 60),
                "groq_quota": groq_quota.snapshot(), "quota_reason": STATE.get('quota_reason')}


def start(payload):
    global THREAD
    requested_visibility = payload.get("visibility", "public")
    if requested_visibility not in {"public", "private"}:
        raise engine.PipelineError("공개 범위를 선택하세요.")


    visibility = "public"
    photo_source = payload.get("photo_source", "news")
    if photo_source not in PHOTO_SOURCES:
        raise engine.PipelineError("사진 수집처를 선택하세요.")
    interval = payload.get("interval_minutes", 30)
    if type(interval) is not int or interval not in INTERVALS:
        raise engine.PipelineError("실행 간격은 30분 또는 1분(테스트용)만 선택할 수 있습니다.")
    with LOCK:
        if STATE["running"]:
            raise engine.PipelineError("자동 실행이 이미 켜져 있습니다.")
        STATE.update(running=True, visibility=visibility, photo_source=photo_source, interval_minutes=interval, stop_requested=False, stopped_reason=None, phase="시작 준비")
        STATE['effective_interval_seconds'] = interval * 60
        STATE['quota_reason'] = None
        _save()
        WAKE.clear()
        THREAD = threading.Thread(target=_loop, name="autopilot", daemon=True)
        THREAD.start()
    _log("info", f"자동 실행 시작 · {VISIBILITIES[visibility]} · {interval}분 간격 (한 회차가 끝난 뒤부터 계산)")
    return status()


def stop(reason="사용자가 멈춤 버튼을 눌렀습니다."):
    with LOCK:
        if not STATE["running"]:
            return status()
        STATE.update(stop_requested=True, stopped_reason=reason, phase="멈추는 중 · 현재 단계가 끝나면 정지")
        _save()
    WAKE.set()
    return status()


def recover():
    """서버를 다시 켜면 로그인부터 다시 해야 해서 자동 실행은 중지"""
    if STATE.get("pending") is None and not STATE["log"]:
        return
    _log("info", "서버가 다시 시작되어 자동 실행이 꺼진 상태입니다. 로그인 후 다시 시작하세요.")


def _loop():
    try:
        while True:
            with LOCK:
                if STATE["stop_requested"]:
                    break
            quota = None
            try:
                _cycle()
            except QuotaWait as exc:
                quota = exc
            except StepError as exc:
                _log("failed", str(exc), step=exc.step, reason=exc.reason)
                _set(stopped_reason=f"실패로 자동 정지 · {exc}")
                break
            except Exception as exc:
                reason = f"예상하지 못한 오류 ({type(exc).__name__}: {str(exc)[:200]})"
                _log("failed", f"{STATE.get('phase', '알 수 없는')} 단계 실패: {reason}", step=STATE.get("phase"), reason=reason)
                _set(stopped_reason=f"실패로 자동 정지 · {reason}")
                break
            if STATE['stop_requested']:
                break
            interval = STATE['interval_minutes'] * 60
            if quota:
                interval = max(interval, math.ceil(quota.seconds) + 5)
            labels = {'TPD':'일일 토큰 한도', 'TPM':'분당 토큰 한도', 'RPD':'일일 요청 한도', 'RPM':'분당 요청 한도',
                      'ITPM':'분당 입력 토큰 한도', 'OTPM':'분당 출력 토큰 한도'}
            reason = labels.get(quota.quota_type, '제공업체 한도 · 종류 미확인') if quota else None
            _set(effective_interval_seconds=interval, quota_reason=reason, stopped_reason=None)
            next_run = datetime.now(engine.KST) + timedelta(seconds=interval)
            _set(phase="AI 한도 회복 대기 · 자동 재개 예정" if quota else "다음 실행 대기",
                 next_run_at=next_run.isoformat(timespec="seconds"))
            if quota:
                _log('waiting', f'{quota.provider} · {reason} · 현재 응답 기준 약 {math.ceil(interval / 60)}분 대기 후 자동 재개합니다. 회복 후에는 설정한 간격으로 돌아갑니다.',
                     retry_at=next_run.isoformat(timespec='seconds'))
            if WAKE.wait(interval):
                break
    finally:
        with LOCK:
            reason = STATE.get("stopped_reason") or "정지됨"
            STATE.update(running=False, stop_requested=False, phase="꺼짐", next_run_at=None,
                         quota_reason=None, effective_interval_seconds=STATE['interval_minutes'] * 60)
            _save()
        _log("info", "자동 실행 정지 · " + reason)


def _step(name):
    with LOCK:
        if STATE["stop_requested"]:
            raise _Stopped()
        STATE["phase"] = name
        STATE['next_run_at'] = None
        _save()


class _Stopped(Exception):
    pass


def _cycle():
    try:
        _run_once()
    except _Stopped:
        pass


def _wait(check, timeout, step, what):
    deadline = time.time() + timeout
    while True:
        value = check()
        if value is not None:
            return value
        if time.time() > deadline:
            raise StepError(step, f"{what}이(가) {timeout // 60}분 안에 끝나지 않았습니다.")
        time.sleep(3)


def _run_once():
    public = STATE["visibility"] == "public"

    step = "이전 글 발행 확인"
    _step(step)
    pending = STATE.get("pending")
    if pending:
        try:
            doc = workflow.document(pending["document_id"])
        except engine.PipelineError:
            doc = None
        if doc and not doc.get("publication"):
            _log("skipped", f"이전 글 「{pending['title']}」이 아직 발행 대기 중이라 이번 회차를 건너뜁니다. 발행 후 '발행 완료 기록'을 눌러주세요.")
            return
        _set(pending=None)

    step = "전용 Chrome 연결 확인"
    _step(step)
    naver = naver_transfer.status()
    if naver["browser"] != "connected":
        raise StepError(step, "전용 Chrome이 연결되지 않았거나 로그인이 필요합니다. ① 전용 Chrome 열기·로그인 후 다시 시작하세요.")
    if naver["active"]:
        _log("skipped", "다른 옮기기 작업이 진행 중이라 이번 회차를 건너뜁니다.")
        return

    # 초안과 검토 두 번을 요청할 여유가 있는지 먼저 확인

    conf = engine.settings()
    if conf.get('AI_PROVIDER') == 'groq':
        import groq_quota
        model = conf.get('GROQ_MODEL', 'openai/gpt-oss-120b')
        seconds = groq_quota.wait_for_post(model)
        if seconds:
            raise QuotaWait(seconds, 'Groq · 작성·검토 2회분 확보 추정', 'TPD')
        seconds = groq_quota.wait_before_request(model,
                                                8000, estimated_requests=2)
        if seconds:
            raise QuotaWait(seconds, 'Groq · 호출 전 잔여량 확인')

    step = "이슈 키워드 선정·초안 작성"
    _step(step)
    try:
        job = workflow.start({"mode": "automatic", "limit": 1, "seeds": [], "window_minutes": 180,
                              "discovery_mode": "multi", "exclude_sensitive": False,

                              "allow_single_article": True})
    except engine.PipelineError as exc:
        if "실행 중인 작업" in str(exc):
            _log("skipped", "다른 초안 작업이 실행 중이라 이번 회차를 건너뜁니다.")
            return
        raise StepError(step, str(exc))
    job = _wait(lambda: next((j for j in workflow.jobs() if j["id"] == job["id"] and j["state"] not in workflow.ACTIVE), None),
                JOB_TIMEOUT, step, "초안 작성")
    if job["state"] == "no_material":
        reasons = "; ".join(f"{s['keyword']}: {s['reason']}" for s in job.get("skipped", [])[:4]) or "후보 없음"
        _log("skipped", f"작성할 수 있는 이슈가 없어 이번 회차를 건너뜁니다. ({reasons})")
        return
    if job["state"] != "completed" or not job.get("documents"):
        if job.get('quota_wait'):
            info = job['quota_wait']

            seconds = max(1, (datetime.fromisoformat(info['retry_at']) - datetime.now(engine.KST)).total_seconds())
            if info.get('quota_type') == 'TPD':
                import groq_quota
                conf = engine.settings()
                seconds = max(seconds, groq_quota.wait_for_post(conf.get('GROQ_MODEL', 'openai/gpt-oss-120b')))
            raise QuotaWait(seconds, info.get('provider', 'AI'), info.get('quota_type'))
        raise StepError(step, job.get("error") or job.get("stage") or job["state"])
    doc = workflow.document(job["documents"][0])
    title = doc["article"]["title"]

    step = "사진 찾기"
    _step(step)
    try:
        photos = _photos(doc, public, STATE.get('photo_source'))
    except engine.PipelineError as exc:
        raise StepError(step, str(exc))

    step = "글에 사진 저장"
    _step(step)
    if photos:
        try:
            doc = workflow.edit(doc["id"], {"revision": doc["revision"], "title": title,
                                            "sections": [{"heading": s["heading"], "text": s["text"]} for s in doc["article"]["sections"]],
                                            "images": photos})
        except engine.PipelineError as exc:
            raise StepError(step, str(exc))

    step = "네이버 편집기 입력"
    _step(step)
    try:
        transfer = naver_transfer.start({"id": doc["id"], "revision": doc["revision"]})
    except engine.PipelineError as exc:
        raise StepError(step, str(exc))
    transfer = _wait(lambda: next((j for j in naver_transfer.jobs() if j["id"] == transfer["id"] and j["state"] not in naver_transfer.ACTIVE), None),
                     TRANSFER_TIMEOUT, step, "네이버 편집기 입력")
    if not transfer["state"].startswith("ready"):
        raise StepError(step, transfer.get("error") or transfer.get("stage") or transfer["state"])

    step = "네이버 " + ("공개" if public else "비공개") + " 발행"
    _step(step)
    try:
        result = naver_transfer.publish(transfer["id"], STATE["visibility"])
    except engine.PipelineError as exc:
        # 편집기에 이미 글이 있어 다시 보내면 두 번 올라갈 수 주의
        raise StepError(step, str(exc))

    step = "발행 기록"
    _step(step)
    try:
        workflow.record_auto_publication(doc["id"], result["url"], STATE["visibility"], doc["revision"])
    except engine.PipelineError as exc:
        raise StepError(step, f"{exc} (네이버에는 발행됨: {result['url']})")
    warnings = " · 서식 확인 필요: " + " ".join(transfer.get("warnings", [])) if transfer.get("warnings") else ""
    _log("ready", f"「{title}」 {'공개' if public else '비공개'} 발행 완료 · 사진 {len(photos)}장 · {result['url']}{warnings}",
         document_id=doc["id"], url=result["url"])


def _photos(doc, public, source=None):
    """공개 범위와 사진 선택 분리"""
    if source == 'reusable' or (source is None and public):
        query = doc.get("keyword") or doc["article"]["title"]
        rows = []
        for search in (media.search_gongu, media.search_commons):
            try:
                rows += search(query)["images"]
            except engine.PipelineError:
                continue
            if len(rows) >= MAX_PHOTOS:
                break
        rows = [r for r in rows if r.get("reusable")]
    else:
        rows = media.news_images(doc)["images"]
    attachments, signatures, sections = [], [], len(doc["article"]["sections"])
    for row in rows:
        if len(attachments) >= MAX_PHOTOS:
            break
        try:
            item = media.import_candidate(row["id"], confirmed=False)
            signature = media.image_signature(item['asset_id'])
            if any(media.same_image(signature, previous) for previous in signatures):
                continue
        except engine.PipelineError:
            continue  # 읽을 수 없는 사진은 다음 후보로
        index = len(attachments)
        signatures.append(signature)
        caption = (row.get("description") or row.get("title") or "자료 사진").strip()
        attachments.append({**item, "after": -1 if index == 0 else min(index - 1, sections - 1),
                            "role": "person" if index == 0 else "direct", "relevance_confirmed": True,
                            "caption": caption[:280], "alt": caption[:280]})
    return attachments
