import torch
from diffusers import StableVideoDiffusionPipeline
from diffusers.utils import load_image, export_to_video
from moviepy.editor import VideoFileClip, AudioFileClip
import moviepy.video.fx.all as vfx
import os
import subprocess
import re


# SVD 영상 생성

def generate_shorts_video(input_image_path, output_video_path):
    print("🚀 Step 4-1: 8GB VRAM 최적화 모드로 SVD 렌더링 시작...")
    import gc
    gc.collect()
    torch.cuda.empty_cache()

    pipe = StableVideoDiffusionPipeline.from_pretrained(
        "stabilityai/stable-video-diffusion-img2vid", 
        torch_dtype=torch.float16, 
        variant="fp16"
    )
    pipe.enable_model_cpu_offload()

    image = load_image(input_image_path).resize((576, 1024))
    generator = torch.manual_seed(42)
    frames = pipe(
        image, 
        width=576,
        height=1024,
        generator=generator, 
        motion_bucket_id=15, 
        noise_aug_strength=0.01, 
        num_frames=14,               
        num_inference_steps=15,      
        decode_chunk_size=1          
    ).frames[0]
    
    extended_frames = frames + frames[::-1] + frames + frames[::-1]
    export_to_video(extended_frames, output_video_path, fps=12)
    
    del pipe
    gc.collect()
    torch.cuda.empty_cache()
    print(f"✅ SVD 비디오 생성 완료: {output_video_path}")



# 화면 비율과 자막을 맞춘 최종 인코딩

def create_final_shorts(video_path, audio_path, output_path, raw_script):
    """미리보기와 같은 하단 중앙 자막"""
    from paid_api_generator import _overlay_subtitles_on_video
    video = VideoFileClip(video_path)
    audio = AudioFileClip(audio_path)
    final = None
    try:
        base = video.fx(vfx.loop, duration=audio.duration).set_audio(audio)
        final = _overlay_subtitles_on_video(base, raw_script, audio.duration)
        final.write_videofile(output_path, fps=24, codec='libx264',
                              audio_codec='aac', logger=None)
    finally:
        if final is not None:
            final.close()
        video.close()
        audio.close()
