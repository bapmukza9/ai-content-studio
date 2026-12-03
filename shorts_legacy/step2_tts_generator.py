import edge_tts
import asyncio
import os
import aiohttp
import importlib
from email.utils import parsedate_to_datetime
from datetime import timezone


def configure_edge_compatibility():
    """Edge TTS 연결 규격 호환"""
    communicate_module = importlib.import_module('edge_tts.communicate')
    constants = importlib.import_module('edge_tts.constants')
    if communicate_module.WSS_URL.startswith('wss://speech.platform.bing.com/'):
        communicate_module.WSS_URL = (
            'wss://api.msedgeservices.com/tts/cognitiveservices/websocket/v1'
            '?Ocp-Apim-Subscription-Key=' + constants.TRUSTED_CLIENT_TOKEN
        )

    def parse_server_date(date):
        try:
            value = parsedate_to_datetime(date)
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            return value.timestamp()
        except (TypeError, ValueError, OverflowError):
            return None

    from edge_tts.drm import DRM
    DRM.parse_rfc2616_date = staticmethod(parse_server_date)


class SpeechGenerationError(RuntimeError):
    """음성 생성 오류 안내"""


def speech_error_message(exc):
    if isinstance(exc, aiohttp.ClientResponseError):
        if exc.status == 403:
            return '무료 음성 서비스(Edge TTS)가 연결을 거절했습니다(403). GPU나 대본 문제가 아닙니다. 서비스 연결이 복구된 뒤 다시 실행하세요. 자동 재시도하지 않았습니다.'
        if exc.status == 429:
            return '무료 음성 서비스의 호출 한도에 도달했습니다(429). 잠시 후 다시 실행하세요. 자동 재시도하지 않았습니다.'
        return f'무료 음성 서비스가 오류를 반환했습니다(HTTP {exc.status}). 잠시 후 다시 실행하세요. 자동 재시도하지 않았습니다.'
    if isinstance(exc, (aiohttp.ClientError, asyncio.TimeoutError)):
        return '무료 음성 서비스에 연결하지 못했습니다. 인터넷 연결과 서비스 상태를 확인하세요. 자동 재시도하지 않았습니다.'
    if isinstance(exc, edge_tts.exceptions.NoAudioReceived):
        return '무료 음성 서비스에서 음성을 받지 못했습니다. 대본과 서비스 상태를 확인하세요. 자동 재시도하지 않았습니다.'
    return None

async def generate_audio(text, output_filename="shorts_audio.mp3"):
    """한국어 음성 파일 생성"""
    configure_edge_compatibility()
    # 한국어 여성 음성
    voice = "ko-KR-SunHiNeural" 
    # 남성 음성 옵션 ko-KR-InJoonNeural

    # 짧은 영상용 음성 속도
    communicate = edge_tts.Communicate(text, voice, rate="+10%")

    # 저장 폴더 준비
    os.makedirs("output", exist_ok=True)
    output_path = os.path.join("output", output_filename)

    # 음성 파일 저장
    try:
        await communicate.save(output_path)
    except Exception as exc:
        # 중간에 실패한 음성 파일 삭제
        if os.path.isfile(output_path):
            os.remove(output_path)
        message = speech_error_message(exc)
        if message:
            raise SpeechGenerationError(message) from None
        raise
    return output_path

def generate_tts_sync(text, output_filename="shorts_audio.mp3"):
    """동기 실행용 TTS 진입점"""
    return asyncio.run(generate_audio(text, output_filename))

# 단독 테스트용 실행 로직
if __name__ == "__main__":
    sample_script = "선풍기 소리 시끄러워서 집중 안 됐죠? 이 무선 미니 선풍기는 진짜 조용해요. 한 번 충전하면 12시간이나 가거든요. 시원한 여름 지금 바로 만나보세요!"
    print("🎙️ TTS 오디오 생성을 시작합니다...")
    
    saved_file = generate_tts_sync(sample_script)
    print(f"✅ 오디오 파일이 성공적으로 저장되었습니다: {saved_file}")
