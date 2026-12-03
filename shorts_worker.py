"""대본·음성·이미지·영상 단계별 실행"""
import json
import os
import shutil
import sys
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'shorts_legacy'))


def execute(request):
    row, stage, method = request['project'], request['stage'], request['method']
    base = ROOT / 'shorts_output' / row['id']
    assets = {role: str((base / relative).resolve()) for role, relative in row['assets'].items()}
    if stage == 'script':
        from step1_script_generator import generate_shorts_script
        text = generate_shorts_script(row['name'], row['description'], assets.get('reference'))
        if not text or text.startswith(('대본 생성 중 오류', '모든 모델에서 대본 생성에 실패')):
            raise ValueError('provider failure')
        return {'script': text}
    if stage == 'tts':
        if method == 'google':
            runtime = ROOT / '.tts-venv' / 'Scripts' / 'python.exe'
            if not runtime.is_file():
                return {'error': 'Google 음성 환경이 없습니다. setup-shorts.ps1을 실행하세요.'}
            try:
                completed = subprocess.run(
                    [str(runtime), str(ROOT / 'google_tts_worker.py'), str(Path(sys.argv[1]).resolve())],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                if completed.returncode:
                    return {'error': 'Google 음성 생성에 실패했습니다. 인터넷 연결과 서비스 상태를 확인하세요.'}
                return json.loads(Path('google-result.json').read_text(encoding='utf-8'))
            except subprocess.TimeoutExpired:
                return {'error': 'Google 음성 생성 시간이 초과됐습니다. 자동 재시도하지 않았습니다.'}
        from step2_tts_generator import generate_tts_sync, SpeechGenerationError
        try:
            path = generate_tts_sync(row['script'])
        except SpeechGenerationError as exc:
            return {'error': str(exc)}
    elif stage == 'image':
        if method == 'reference':
            os.makedirs('output', exist_ok=True)
            path = 'output/reference' + Path(assets['reference']).suffix
            shutil.copyfile(assets['reference'], path)
        elif method == 'local':
            from step3_image_generator import generate_product_image
            path = generate_product_image(row['name'], row['script'], assets.get('reference'))
        else:
            from paid_api_generator import generate_paid_image
            path = generate_paid_image(row['name'], row['script'], assets.get('reference'), request.get('image_model') or 'gpt-image-2.5-flare')
    elif stage == 'subtitle':
        from paid_api_generator import generate_subtitle_test_video
        path = generate_subtitle_test_video(row['script'], assets.get('audio'), duration=5)
    elif stage == 'video':
        if method == 'local':
            from step4_video_editor import generate_shorts_video, create_final_shorts
            os.makedirs('output', exist_ok=True)
            generate_shorts_video(assets['image'], 'output/local.mp4')
            path = 'output/final.mp4'
            create_final_shorts('output/local.mp4', assets['audio'], path, row['script'])
        else:
            from paid_api_generator import generate_paid_video
            path = generate_paid_video(assets['image'], row['script'], assets['audio'])
    else:
        raise ValueError('stage')
    return {'path': str(Path(path).resolve())}


if __name__ == '__main__':
    target = Path(sys.argv[1]).resolve()
    try:
        result = execute(json.loads(target.read_text(encoding='utf-8')))
    except ModuleNotFoundError:
        result = {'error': '쇼츠 제작 라이브러리를 찾지 못했습니다. setup-shorts.ps1을 실행하세요.'}
    except Exception:
        result = {'error': '이 단계를 완료하지 못했습니다. API 연결·입력 자료·GPU 상태를 확인하세요. 자동 재시도하지 않았습니다.'}
    target.with_name('result.json').write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
