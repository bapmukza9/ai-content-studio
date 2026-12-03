import os
import time
import math
import base64
import io
import re
import mimetypes
import requests
import numpy as np
from openai import OpenAI
from moviepy.editor import (
    ColorClip, ImageClip, VideoFileClip, CompositeVideoClip,
    AudioFileClip, concatenate_videoclips
)
from moviepy.audio.AudioClip import CompositeAudioClip
from PIL import Image, ImageDraw, ImageFont


# OpenAI 상품 이미지 생성

def generate_paid_image(product_name, script, image_path=None, image_model='gpt-image-2.5-flare'):
    """OpenAI 상품 이미지 생성"""
    if image_model not in {'gpt-image-2.5-flare', 'gpt-image-2.5-sunburst'}:
        raise ValueError('유료 이미지 모델을 다시 선택하세요.')
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise ValueError("OPENAI_API_KEY가 설정되지 않았어. .env 파일을 확인해 줘.")

    client = OpenAI(api_key=api_key, timeout=180, max_retries=0)
    os.makedirs("output", exist_ok=True)
    output_path = os.path.join("output", "paid_step3_dalle.jpg")
    TARGET_W, TARGET_H = 1024, 1536

    # 공통 프롬프트
    prompt = (
        f"제품명: {product_name}. 장면: {script}. "
        "이 제품이 실제로 사용되는 자연스럽고 감성적인 숏폼 영상 장면을 만들어줘. "
        "제품의 색상, 형태, 디자인을 최대한 살리되 배경 환경에 완전히 녹아드는 photorealistic 합성 이미지. "
        "9:16 세로 포맷, YouTube Shorts 스타일. "
        "소프트한 시네마틱 조명, 자연스러운 심도. "
        "제품을 사용하는 사람의 손/팔/몸통은 보여도 되지만 얼굴은 절대 나오지 않게. "
        "텍스트, 자막, 워터마크 없음."
    )

    try:
        if image_path and os.path.exists(image_path):
            # 상품 사진을 참조해 장면 생성
            print("💎 제품 이미지를 참조해 자연스러운 장면 생성 중...")

            orig = Image.open(image_path).convert("RGB")
            orig = orig.resize((TARGET_W, TARGET_H), Image.LANCZOS)
            img_buf = io.BytesIO()
            orig.save(img_buf, format="PNG")
            img_buf.seek(0)

            response = client.images.edit(
                model=image_model,
                quality='medium',
                image=("image.png", img_buf, "image/png"),
                prompt=prompt,
                size=f"{TARGET_W}x{TARGET_H}",
                n=1,
            )
        else:
            # 문구로 전체 장면 생성
            print("💎 텍스트 프롬프트만으로 이미지 생성 중...")
            response = client.images.generate(
                model=image_model,
                quality='medium',
                prompt=prompt,
                size=f"{TARGET_W}x{TARGET_H}",
                n=1,
            )

        image_bytes = base64.b64decode(response.data[0].b64_json)
        Image.open(io.BytesIO(image_bytes)).convert("RGB").save(output_path, "JPEG", quality=95)
        print(f"✅ 이미지 생성 완료: {output_path}")
        return output_path

    except Exception as e:
        raise Exception(f"GPT Image API 호출 실패: {e}")



# 자막 공통 유틸


def _load_font(fontsize):
    font_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
    os.makedirs(font_dir, exist_ok=True)
    noto_path = os.path.join(font_dir, "NotoSansKR-Black.otf")

    if not os.path.exists(noto_path):
        try:
            print("🔤 Noto Sans KR Black 폰트 다운로드 중...")
            r = requests.get(
                "https://github.com/googlefonts/noto-cjk/raw/main/Sans/OTF/Korean/NotoSansCJKkr-Black.otf",
                timeout=20
            )
            if r.status_code == 200:
                with open(noto_path, "wb") as f:
                    f.write(r.content)
                print(f"✅ 폰트 저장: {noto_path}")
        except Exception as e:
            print(f"⚠️ 폰트 다운로드 실패: {e}")

    for fp in [noto_path,
               "C:/Windows/Fonts/NanumGothicExtraBold.ttf",
               "C:/Windows/Fonts/NanumGothicBold.ttf",
               "C:/Windows/Fonts/malgun.ttf",
               "C:/Windows/Fonts/gulim.ttc",
               "/usr/share/fonts/truetype/nanum/NanumGothicExtraBold.ttf",
               "/System/Library/Fonts/Supplemental/AppleGothic.ttf"]:
        if fp and os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, fontsize)
            except Exception:
                continue
    return ImageFont.load_default()


def _split_script_to_chunks(script, max_chars=15):
    parts = re.split(r'(?<=[.!?,])\s*', script.strip())
    parts = [p.strip() for p in parts if p.strip()]
    chunks = []
    for part in parts:
        words = part.split()
        current = ""
        for word in words:
            if not current:
                current = word
            elif len(current) + 1 + len(word) <= max_chars:
                current += " " + word
            else:
                chunks.append(current)
                current = word
        if current:
            chunks.append(current)
    return chunks if chunks else [script]


def _make_subtitle_frame(text, video_w, video_h, fontsize=44, stroke_width=4):
    """투명 배경 자막 이미지"""
    font = _load_font(fontsize)

    # 어절 단위 줄바꿈
    words = text.split()
    lines, cur = [], ""
    for word in words:
        test = (cur + " " + word).strip()
        if len(test) <= 15:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    wrapped = "\n".join(lines)

    # 텍스트 크기 측정 (stroke 포함)
    dummy = Image.new("RGBA", (1, 1))
    draw_dummy = ImageDraw.Draw(dummy)
    bbox = draw_dummy.multiline_textbbox(
        (0, 0), wrapped, font=font, spacing=10, stroke_width=stroke_width
    )
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    pad_x, pad_y = stroke_width + 4, stroke_width + 4
    canvas_w = text_w + pad_x * 2
    canvas_h = text_h + pad_y * 2

    # 완전 투명 배경 캔버스 (검은 박스 없음)
    txt_canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(txt_canvas)

    # 외곽선(검은색) 먼저 그리고 흰 텍스트 위에 덮기
    draw.multiline_text(
        (pad_x - bbox[0], pad_y - bbox[1]), wrapped, font=font,
        fill=(255, 255, 255, 255),          # 흰 텍스트
        stroke_fill=(0, 0, 0, 255),         # 검은 외곽선
        stroke_width=stroke_width,
        align="center", spacing=10
    )

    # 전체 프레임 크기 투명 캔버스에 텍스트 붙이기
    x = (video_w - canvas_w) // 2
    y = max(0, int(video_h * 0.82) - canvas_h)
    frame = Image.new("RGBA", (video_w, video_h), (0, 0, 0, 0))
    frame.paste(txt_canvas, (x, y), txt_canvas)
    return np.array(frame)


def _portrait_video(video_clip, width=576, height=1024):
    """미리보기와 같은 9:16 크롭"""
    factor = max(width / video_clip.w, height / video_clip.h)
    resized = video_clip.resize(factor)
    return resized.crop(x_center=resized.w / 2, y_center=resized.h / 2,
                        width=width, height=height)


def _overlay_subtitles_on_video(video_clip, script, total_duration):
    """영상 하단 중앙 자막 합성"""
    video_clip = _portrait_video(video_clip)
    W, H = video_clip.w, video_clip.h
    chunks = _split_script_to_chunks(script, max_chars=15)
    chunk_dur = total_duration / len(chunks)

    subtitle_clips = []
    for i, chunk in enumerate(chunks):
        rgba_frame = _make_subtitle_frame(chunk, W, H, fontsize=max(24, round(W * 44 / 784)))
        rgb_frame  = rgba_frame[:, :, :3]
        alpha_mask = rgba_frame[:, :, 3]    # 알파채널

        sub_clip = (
            ImageClip(rgb_frame, ismask=False)
            .set_position((0, 0))
            .set_duration(chunk_dur)
            .set_start(i * chunk_dur)
            .set_mask(ImageClip(alpha_mask / 255.0, ismask=True).set_duration(chunk_dur).set_start(i * chunk_dur))
        )
        subtitle_clips.append(sub_clip)

    # 검은 화면 방지용 영상 크기 지정
    return CompositeVideoClip([video_clip] + subtitle_clips, size=(W, H))



# 자막 미리보기용 테스트 영상


def generate_subtitle_test_video(script, audio_path=None, duration=5):
    print("🔤 자막 타이밍 테스트 영상 생성 중...")
    os.makedirs("output", exist_ok=True)
    output_path = "output/subtitle_test.mp4"
    W, H = 576, 1024  # 완성 영상과 같은 9:16

    if audio_path and os.path.exists(audio_path):
        audio_clip = AudioFileClip(audio_path)
        total_duration = audio_clip.duration
        print(f"🎵 TTS 길이: {total_duration:.1f}초")
    else:
        audio_clip = None
        total_duration = float(duration)

    chunks = _split_script_to_chunks(script, max_chars=15)
    n = len(chunks)
    chunk_dur = total_duration / n
    print(f"📝 {n}개 청크 (청크당 {chunk_dur:.2f}초): {chunks}")

    clips = []
    for chunk in chunks:
        bg = ColorClip(size=(W, H), color=(30, 30, 30), duration=chunk_dur)
        rgba = _make_subtitle_frame(chunk, W, H, fontsize=max(24, round(W * 44 / 784)))
        rgb, alpha = rgba[:, :, :3], rgba[:, :, 3]
        sub = (
            ImageClip(rgb, ismask=False)
            .set_duration(chunk_dur)
            .set_mask(ImageClip(alpha / 255.0, ismask=True).set_duration(chunk_dur))
        )
        clips.append(CompositeVideoClip([bg, sub], size=(W, H)))

    final_video = concatenate_videoclips(clips, method="compose")

    if audio_clip:
        final_video = final_video.set_audio(audio_clip)
        final_video.write_videofile(output_path, fps=24, codec="libx264", audio_codec="aac", logger=None)
    else:
        final_video.write_videofile(output_path, fps=24, codec="libx264", audio=False, logger=None)

    print(f"✅ 자막 테스트 영상 완료: {output_path}")
    return output_path



# fal.ai에서 Kling 영상 생성


def generate_paid_video(image_path, script, audio_path=None):
    """Kling 영상과 음성 합성"""
    import fal_client

    api_key = os.getenv("FAL_KEY")
    if not api_key:
        raise ValueError("FAL_KEY가 설정되지 않았어. .env 파일에 FAL_KEY=your_key 추가해줘.")

    os.environ["FAL_KEY"] = api_key
    os.makedirs("output", exist_ok=True)
    raw_video_path    = "output/kling_raw.mp4"
    adjusted_path     = "output/kling_adjusted.mp4"
    final_video_path  = "output/paid_generated_kling_video.mp4"

    # TTS 길이 파악
    if audio_path and os.path.exists(audio_path):
        tts_clip = AudioFileClip(audio_path)
        target_duration = tts_clip.duration
        print(f"🎵 TTS 길이: {target_duration:.1f}초")
    else:
        tts_clip = None
        target_duration = 8.0

    req_duration = min(int(target_duration) + 1, 10)  # Kling 최대 10초

    # 프롬프트
    video_prompt = (
        f"{script} "
        "Portrait 9:16 vertical video for YouTube Shorts. "
        "Camera: over-the-shoulder or from-behind angle. "
        "Show only hands, arms, torso — face must NOT appear. "
        "Soft cinematic lighting, smooth natural motion, photorealistic product usage scene."
    )

    print("🎬 Kling 3.0 Standard에 영상 생성 요청 중...")
    print(f"📐 9:16 세로 | 요청 길이: {req_duration}초 | 목표: {target_duration:.1f}초")

    try:
        # 이미지 fal.ai 업로드
        print("📤 이미지 업로드 중...")
        with open(image_path, "rb") as f:
            image_url = fal_client.upload(f.read(), mimetypes.guess_type(image_path)[0] or "image/jpeg")
        print(f"✅ 이미지 업로드 완료")

        # Kling 3.0 Standard 호출
        # Kling 효과음 생성
        def on_queue_update(update):
            if isinstance(update, fal_client.InProgress):
                for log in update.logs:
                    print(f"   [{log['message']}]")

        result = fal_client.subscribe(
            "fal-ai/kling-video/v3/standard/image-to-video",
            arguments={
                "prompt": video_prompt,
                "start_image_url": image_url,
                "duration": str(req_duration),
                "generate_audio": True,   # 효과음 생성 활성화
            },
            with_logs=True,
            on_queue_update=on_queue_update,
        )

        # 영상 다운로드
        video_url = result["video"]["url"]
        print(f"⬇️ 영상 다운로드 중...")
        resp = requests.get(video_url, timeout=120)
        with open(raw_video_path, "wb") as f:
            f.write(resp.content)
        print(f"✅ Kling 원본 영상 저장: {raw_video_path}")

        # 음성 길이에 맞게 루프/클립
        _fit_video_to_duration(raw_video_path, adjusted_path, target_duration)

        # 자막 오버레이 (검은화면 수정판)
        print("📝 자막 오버레이 중...")
        base_clip = VideoFileClip(adjusted_path)
        W, H = base_clip.w, base_clip.h
        video_with_subs = _overlay_subtitles_on_video(base_clip, script, target_duration)

        # 영상 효과음과 TTS 합성
        # 원본 클립에 포함된 Kling 효과음
        raw_clip = VideoFileClip(raw_video_path)
        if raw_clip.audio is not None and tts_clip is not None:
            print("🎵 효과음 + TTS 믹싱 중...")
            sfx_audio = (
                raw_clip.audio
                .set_duration(target_duration)
                .volumex(0.35)   # 효과음은 낮게 (35%)
            )
            tts_audio = tts_clip.volumex(1.0)  # TTS는 원래 볼륨
            mixed_audio = CompositeAudioClip([sfx_audio, tts_audio])
            video_with_subs = video_with_subs.set_audio(mixed_audio)
            print("✅ 효과음 + TTS 믹싱 완료 (효과음 35%, TTS 100%)")

        elif tts_clip is not None:
            # 효과음 없으면 TTS만
            video_with_subs = video_with_subs.set_audio(tts_clip)

        elif raw_clip.audio is not None:
            # TTS 없으면 효과음만
            sfx_audio = raw_clip.audio.set_duration(target_duration)
            video_with_subs = video_with_subs.set_audio(sfx_audio)

        video_with_subs.write_videofile(
            final_video_path,
            fps=24, codec="libx264", audio_codec="aac", logger=None
        )

        base_clip.close()
        raw_clip.close()
        print(f"🎉 최종 영상 완료: {final_video_path}")
        return final_video_path

    except Exception as e:
        raise Exception(f"Kling 3.0 API 호출 실패: {e}")


def _fit_video_to_duration(src_path, dst_path, target_duration):
    """목표 길이에 맞춰 반복 또는 자르기"""
    clip = VideoFileClip(src_path)
    vid_dur = clip.duration
    if vid_dur >= target_duration:
        final = clip.subclip(0, target_duration)
    else:
        loops = math.ceil(target_duration / vid_dur)
        looped = concatenate_videoclips([clip] * loops)
        final = looped.subclip(0, target_duration)
    # 영상과 오디오 함께 저장
    final.write_videofile(dst_path, codec="libx264", audio_codec="aac", logger=None)
    clip.close()
    print(f"✅ 영상 길이 조정 ({vid_dur:.1f}초 → {target_duration:.1f}초)")
