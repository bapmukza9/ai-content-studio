"""별도 환경에서 Google 음성 생성"""
import json
import sys
from pathlib import Path
from gtts import gTTS


def generate(request_path):
    request = json.loads(Path(request_path).read_text(encoding='utf-8'))
    path = Path('output/google_audio.mp3').resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        gTTS(request['project']['script'], lang='ko', timeout=20).save(str(path))
        if not path.stat().st_size:
            raise ValueError('empty audio')
        return {'path': str(path)}
    except Exception:
        path.unlink(missing_ok=True)
        return {'error': 'Google 음성을 받지 못했습니다. 인터넷 연결과 서비스 상태를 확인하세요. 자동 재시도하지 않았습니다.'}


if __name__ == '__main__':
    Path('google-result.json').write_text(
        json.dumps(generate(sys.argv[1]), ensure_ascii=False), encoding='utf-8')
