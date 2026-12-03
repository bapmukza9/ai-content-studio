"""쇼츠 프로젝트 보관 및 생성 단계 실행"""
import base64
import copy
import io
import json
import os
import re
import subprocess
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import engine
import workflow

ROOT = engine.ROOT
RUNTIME = ROOT / '.shorts-venv' / 'Scripts' / 'python.exe'
LOCK = threading.RLock()
POOL = ThreadPoolExecutor(max_workers=1)
ACTIVE = {'queued', 'running'}
FIELDS = {'reference', 'audio', 'image', 'video', 'subtitle'}


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{16}', value):
        raise engine.PipelineError('쇼츠 프로젝트 번호를 확인하세요.')
    return value


def folder(value):
    return ROOT / 'shorts_output' / identifier(value)


def project(value, include_deleted=False):
    with LOCK:
        path = folder(value) / 'project.json'
        if not path.is_file():
            raise engine.PipelineError('쇼츠 프로젝트를 찾지 못했습니다.')
        row = json.loads(path.read_text(encoding='utf-8'))
        if row.get('deleted_at') and not include_deleted:
            raise engine.PipelineError('휴지통으로 이동한 쇼츠입니다. 보관함의 휴지통에서 복원하세요.')
        return row


def projects(deleted=False):
    with LOCK:
        rows = [json.loads(p.read_text(encoding='utf-8')) for p in (ROOT / 'shorts_output').glob('*/project.json')]
    return sorted((p for p in rows if bool(p.get('deleted_at')) == deleted), key=lambda p: p['updated_at'], reverse=True)


def set_deleted(payload, deleted):
    with LOCK:
        row = project(payload.get('id'), include_deleted=True)
        if type(payload.get('revision')) is not int or payload['revision'] != row['revision']:
            raise engine.PipelineError('프로젝트가 변경됐습니다. 보관함을 새로고침하세요.')
        if any(j['project_id'] == row['id'] and j['state'] in ACTIVE for j in jobs()):
            raise engine.PipelineError('생성 중인 쇼츠는 삭제하거나 복원할 수 없습니다. 완료 후 다시 시도하세요.')
        if deleted:
            row['deleted_at'] = workflow.now()
        else:
            row.pop('deleted_at', None)
        row.update(revision=row['revision'] + 1, updated_at=workflow.now())
        workflow.write(folder(row['id']) / 'project.json', row)
        return row


def jobs():
    with LOCK:
        rows = [json.loads(p.read_text(encoding='utf-8')) for p in (ROOT / 'shorts_jobs').glob('*.json')]
    return sorted(rows, key=lambda j: j['created_at'], reverse=True)


def keys():
    local = engine.read_env(ROOT / '.env')
    return {name: os.getenv(name) or local.get(name) or ''
            for name in ['GEMINI_API_KEY', 'GOOGLE_API_KEY', 'OPENAI_API_KEY', 'FAL_KEY']}


def status():
    conf = keys()
    return {'runtime_ready': RUNTIME.is_file(), 'script_ready': bool(conf['GEMINI_API_KEY'] or conf['GOOGLE_API_KEY']),
            'image_ready': bool(conf['OPENAI_API_KEY']), 'video_ready': bool(conf['FAL_KEY']),
            'active': next((j for j in jobs() if j['state'] in ACTIVE), None)}


def save(payload):
    with LOCK:
        name, description, script = payload.get('name', ''), payload.get('description', ''), payload.get('script', '')
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
            raise engine.PipelineError('상품명은 1~120자로 입력하세요.')
        if not isinstance(description, str) or len(description) > 4000 or not isinstance(script, str) or len(script) > 3000:
            raise engine.PipelineError('상품 설명 또는 대본 길이를 확인하세요.')
        if payload.get('id'):
            row = project(payload['id'])
            if type(payload.get('revision')) is not int or payload['revision'] != row['revision']:
                raise engine.PipelineError('다른 화면에서 수정됐습니다. 쇼츠 보관함에서 다시 열어주세요.')
            if any(j['project_id'] == row['id'] and j['state'] in ACTIVE for j in jobs()):
                raise engine.PipelineError('이 프로젝트를 생성 중입니다. 완료 후 수정하세요.')
            # 이전 결과물은 해당 버전에서만 표시
            if script.strip() != row['script']:
                row['assets'] = {k: v for k, v in row['assets'].items() if k == 'reference'}
            elif name.strip() != row['name'] or description.strip() != row['description']:
                row['assets'] = {k: v for k, v in row['assets'].items() if k in {'reference', 'audio'}}
        else:
            row = {'id': uuid.uuid4().hex[:16], 'created_at': workflow.now(), 'revision': 0, 'assets': {}}
        row.update(name=name.strip(), description=description.strip(), script=script.strip(),
                   updated_at=workflow.now(), revision=row['revision'] + 1)
        workflow.write(folder(row['id']) / 'project.json', row)
        return row


def upload(payload):
    from PIL import Image
    with LOCK:
        row = project(payload.get('id'))
        if type(payload.get('revision')) is not int or payload['revision'] != row['revision']:
            raise engine.PipelineError('최신 쇼츠 프로젝트를 다시 열어주세요.')
        if any(j['project_id'] == row['id'] and j['state'] in ACTIVE for j in jobs()):
            raise engine.PipelineError('생성 완료 후 사진을 바꿔주세요.')
        try:
            raw = base64.b64decode(payload.get('data', ''), validate=True)
            if not 0 < len(raw) <= 8_000_000:
                raise ValueError()
            image = Image.open(io.BytesIO(raw))
            if image.format not in {'PNG', 'JPEG', 'WEBP'} or image.width * image.height > 24_000_000:
                raise ValueError()
            image.verify()
        except Exception:
            raise engine.PipelineError('JPG·PNG·WebP 사진을 8MB / 2400만 화소 이하로 올려주세요.') from None
        suffix = {'PNG': '.png', 'JPEG': '.jpg', 'WEBP': '.webp'}[image.format]
        name = 'reference-' + uuid.uuid4().hex[:16] + suffix
        path = folder(row['id']) / name
        path.write_bytes(raw)
        row['assets'] = {k: v for k, v in row['assets'].items() if k == 'audio'}
        row['assets']['reference'] = name
        row.update(revision=row['revision'] + 1, updated_at=workflow.now())
        workflow.write(folder(row['id']) / 'project.json', row)
        return row


def asset(value, role):
    if role not in FIELDS:
        raise engine.PipelineError('쇼츠 파일 형식을 확인하세요.')
    row = project(value)
    relative = row['assets'].get(role)
    if not relative:
        raise engine.PipelineError('아직 생성된 파일이 없습니다.')
    base = folder(value).resolve()
    path = (base / relative).resolve()
    if not path.is_relative_to(base) or not path.is_file() or path.suffix not in {'.jpg', '.png', '.webp', '.mp3', '.mp4'}:
        raise engine.PipelineError('쇼츠 파일을 찾지 못했습니다.')
    return path


def update_job(value, **changes):
    with LOCK:
        path = ROOT / 'shorts_jobs' / (identifier(value) + '.json')
        row = json.loads(path.read_text(encoding='utf-8'))
        row.update(changes, updated_at=workflow.now())
        workflow.write(path, row)
        return row


def start(payload):
    with LOCK:
        if any(j['state'] in ACTIVE for j in jobs()):
            raise engine.PipelineError('쇼츠 작업이 실행 중입니다. 완료 후 다음 작업을 시작하세요.')
        row = project(payload.get('id'))
        if type(payload.get('revision')) is not int or payload['revision'] != row['revision']:
            raise engine.PipelineError('최신 쇼츠 프로젝트를 다시 열어주세요.')
        stage, method = payload.get('stage'), payload.get('method', 'paid')
        image_model = payload.get('image_model', 'gpt-image-2.5-flare')
        if stage == 'image' and method == 'paid':
            import image_models
            try:
                image_models.validate(image_model)
            except ValueError as exc:
                raise engine.PipelineError(str(exc)) from None
        if stage not in {'script', 'tts', 'image', 'video', 'subtitle'} or method not in {'paid', 'local', 'reference', 'google'}:
            raise engine.PipelineError('쇼츠 생성 단계를 확인하세요.')
        if method == 'google' and stage != 'tts':
            raise engine.PipelineError('Google 음성은 음성 생성 단계에서만 사용할 수 있습니다.')
        if stage in {'tts', 'subtitle'} and method != 'google':
            method = 'local'
        if stage != 'script' and not row['script']:
            raise engine.PipelineError('먼저 대본을 작성하거나 생성해 주세요.')
        if stage == 'image' and method == 'reference' and not row['assets'].get('reference'):
            raise engine.PipelineError('먼저 상품 사진을 업로드하세요.')
        if stage == 'video' and (not row['assets'].get('image') or not row['assets'].get('audio')):
            raise engine.PipelineError('먼저 음성과 이미지를 준비하세요.')
        ready = status()
        if not ready['runtime_ready']:
            raise engine.PipelineError('쇼츠 실행 환경이 없습니다. setup-shorts.ps1을 실행하세요.')
        if stage == 'script' and not ready['script_ready'] or stage == 'image' and method == 'paid' and not ready['image_ready'] or stage == 'video' and method == 'paid' and not ready['video_ready']:
            raise engine.PipelineError('생성 API 연결을 확인하세요. 기존 프로젝트 .env의 키를 사용합니다.')
        jid = uuid.uuid4().hex[:16]
        job = {'id': jid, 'project_id': row['id'], 'revision': row['revision'], 'stage': stage,
               'method': method, 'image_model': image_model if stage == 'image' and method == 'paid' else None,
               'state': 'queued', 'created_at': workflow.now(), 'error': ''}
        workflow.write(ROOT / 'shorts_jobs' / (jid + '.json'), job)
        POOL.submit(run, job, copy.deepcopy(row))
        return job


def run(job, row):
    try:
        update_job(job['id'], state='running')
        directory = folder(row['id']) / job['id']
        directory.mkdir(parents=True, exist_ok=True)
        snapshot = {**job, 'project': row}
        workflow.write(directory / 'request.json', snapshot)
        env = {**os.environ, **{k: v for k, v in keys().items() if v}, 'PYTHONIOENCODING': 'utf-8'}
        env.setdefault('GOOGLE_API_KEY', env.get('GEMINI_API_KEY', ''))
        completed = subprocess.run([str(RUNTIME), '-X', 'utf8', str(ROOT / 'shorts_worker.py'), str(directory / 'request.json')],
                                   cwd=directory, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   timeout=1800, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        path = directory / 'result.json'
        if completed.returncode or not path.is_file():
            raise engine.PipelineError('쇼츠 생성 중 오류가 발생했습니다. 실행 환경과 API 연결을 확인하세요.')
        result = json.loads(path.read_text(encoding='utf-8'))
        if result.get('error'):
            raise engine.PipelineError(result['error'])
        with LOCK:
            current = project(row['id'])
            if current['revision'] != row['revision']:
                raise engine.PipelineError('실행 중 프로젝트가 바뀌어 이전 결과를 적용하지 않았습니다.')
            if job['stage'] == 'script':
                current['script'] = result['script']
                current['assets'] = {k: v for k, v in current['assets'].items() if k == 'reference'}
            else:
                role = {'tts': 'audio'}.get(job['stage'], job['stage'])
                path = Path(result['path']).resolve()
                if not path.is_relative_to(directory.resolve()) or not path.is_file() or not path.stat().st_size:
                    raise engine.PipelineError('생성 결과 파일을 확인하지 못했습니다.')
                # 입력이 바뀌면 이후 단계 결과 초기화
                downstream = {'audio': {'video', 'subtitle'}, 'image': {'video'}}.get(role, set())
                current['assets'] = {k: v for k, v in current['assets'].items() if k not in downstream}
                current['assets'][role] = str(path.relative_to(folder(row['id']).resolve()))
            current.update(revision=current['revision'] + 1, updated_at=workflow.now())
            workflow.write(folder(row['id']) / 'project.json', current)
        update_job(job['id'], state='completed')
    except subprocess.TimeoutExpired:
        update_job(job['id'], state='failed', error='생성 시간을 초과했습니다. 자동 재시도하지 않았습니다.')
    except engine.PipelineError as exc:
        update_job(job['id'], state='failed', error=str(exc))
    except Exception:
        update_job(job['id'], state='failed', error='쇼츠 작업을 완료하지 못했습니다. 자동 재시도하지 않았습니다.')


def recover():
    for job in jobs():
        if job['state'] in ACTIVE:
            update_job(job['id'], state='interrupted', error='서버가 재시작됐습니다. 비용 중복을 막기 위해 자동 재실행하지 않았습니다.')
