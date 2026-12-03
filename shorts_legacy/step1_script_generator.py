import os
import time
from dotenv import load_dotenv
from PIL import Image

from google import genai
from google.genai import types

load_dotenv()
client = genai.Client()

# 재시도할 모델 우선순위
# 1순위: gemini-2.5-flash (고품질)
# 2순위: gemini-2.5-flash-lite (경량, 할당량 여유 많음)
# 3순위: gemini-2.5-pro (가장 강력한 fallback)
_MODELS = [
    "gemini-2.5-flash",       # 1순위: 빠르고 무료 할당량 넉넉
    "gemini-2.5-flash-lite",  # 2순위: 더 가볍고 할당량 여유 많음 (2.0-flash 대체)
    "gemini-2.5-pro",         # 3순위: 최후 수단, 유료지만 가장 안정적
]

_SYSTEM_INSTRUCTION = """
당신은 100만 유튜브 쇼츠/틱톡 뷰를 만들어내는 천재 커머스 카피라이터입니다.
사용자가 제공하는 제품 정보(및 이미지)를 분석하여 15초짜리 숏폼 영상 대본을 작성하세요.

[엄격한 작성 규칙]
1. 길이는 반드시 한국어 기준 50~70자 내외로 작성하세요. (사람이 자연스럽게 말할 때 12~15초 분량)
2. 구조: [후킹(시선 집중)] -> [핵심 소구점 1개] -> [구매 행동 유도(CTA)]
3. 말투: 2030 세대가 듣기 편하고 친근한 경어체(~해요, ~인가요?, ~거든요)
4. 출력 포맷: 지시문(예: [화면 전환], (웃으며)), 이모지, "대본:" 같은 제목을 절대 넣지 마세요.
   오직 성우가 소리 내어 읽을 '순수 텍스트(Text)'만 출력하세요.
"""


def _is_retryable(error_msg: str) -> bool:
    """일시적 오류 판별"""
    retryable_keywords = [
        "503", "UNAVAILABLE",
        "429", "RESOURCE_EXHAUSTED", "quota",
        "500", "INTERNAL",
        "overloaded", "timeout", "deadline",
    ]
    lower = error_msg.lower()
    return any(k.lower() in lower for k in retryable_keywords)


def _call_with_retry(model: str, contents: list, max_attempts: int = 6) -> str:
    """Gemini 호출 및 재시도"""
    # 대기 시간: 2, 4, 8, 16, 30, 30초 (총 6회)
    delays = [2, 4, 8, 16, 30, 30]

    for attempt in range(max_attempts):
        try:
            response = client.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=_SYSTEM_INSTRUCTION,
                    temperature=0.7,
                )
            )
            return response.text.strip()

        except Exception as e:
            err = str(e)
            if not _is_retryable(err):
                # 할당량 외 오류(인증 실패 등)는 바로 올려보냄
                raise

            if attempt < max_attempts - 1:
                wait = delays[attempt]
                print(f"  ⚠️  [{model}] 일시 오류, {wait}초 후 재시도 ({attempt + 1}/{max_attempts - 1})...")
                time.sleep(wait)
            else:
                raise   # 마지막 시도까지 실패


def generate_shorts_script(product_name: str,
                            product_desc: str = "",
                            image_path: str = None) -> str:
    """상품 정보 기반 쇼츠 대본 생성"""
    # 프롬프트 구성
    prompt_text = f"제품명: {product_name}\n"
    if product_desc:
        prompt_text += f"제품 설명: {product_desc}\n"
    prompt_text += "\n이 정보를 바탕으로 트렌디한 숏폼 대본을 작성해 줘."

    contents = [prompt_text]

    if image_path and os.path.exists(image_path):
        try:
            contents.append(Image.open(image_path))
        except Exception as e:
            print(f"⚠️  이미지 로드 실패 (이미지 없이 진행): {e}")

    # 모델 폴백 루프
    last_error = ""
    for model in _MODELS:
        try:
            print(f"🤖 [{model}] 대본 생성 중...")
            result = _call_with_retry(model, contents, max_attempts=6)
            print(f"✅ [{model}] 대본 생성 완료")
            return result

        except Exception as e:
            last_error = str(e)
            if _is_retryable(last_error):
                print(f"  ❌ [{model}] 재시도 소진, 다음 모델로 전환...")
                continue
            else:
                # 인증 오류 등 재시도 무의미한 경우 즉시 사용자에게 안내
                return f"대본 생성 중 오류가 발생했습니다: {last_error}"

    # 모든 모델 실패
    return (
        "모든 모델에서 대본 생성에 실패했습니다. "
        "잠시 후 다시 시도하거나 GEMINI_API_KEY를 확인해 주세요.\n"
        f"마지막 오류: {last_error}"
    )



# 테스트 실행

if __name__ == "__main__":
    print("🎬 [Step 1] AI 숏폼 대본 생성 테스트\n")

    test_product  = "탁상용 무선 미니 선풍기"
    test_desc     = "소음이 거의 없고, 한 번 충전하면 12시간 지속됨. 캠핑용으로도 좋음."
    test_img_path = "test_fan_image.jpg"

    print(f"📦 제품명: {test_product}")
    print("로딩 중...\n")

    result = generate_shorts_script(
        product_name=test_product,
        product_desc=test_desc,
        image_path=test_img_path if os.path.exists(test_img_path) else None,
    )

    print("\n✅ [생성된 15초 숏폼 대본]")
    print("-" * 50)
    print(result)
    print("-" * 50)
    print(f"글자 수: {len(result)}자")
