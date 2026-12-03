import os
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["HF_HUB_DISABLE_SYMLINKS"] = "1"

import torch
from PIL import Image, ImageOps
from rembg import remove
from diffusers import AutoPipelineForInpainting, AutoPipelineForText2Image

def generate_product_image(product_name, script, image_path=None):
    """상품 사진 합성과 배경 이미지 생성"""
    print("🚀 로컬 GPU를 가동하여 이미지 생성을 시작합니다...")
    
    output_dir = "output"
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, "step3_generated_image.jpg")

# 상품 배경과 손 모양 지시
    prompt = (
        f"A photorealistic product photography of a person naturally holding and using {product_name}. "
        f"Context: {script}. "
        "masterpiece, 8k resolution, soft cinematic lighting, depth of field, "
        "perfectly detailed human hands, flawless fingers, natural grip, professional hand model, correct hand anatomy, " # 손과 그립감 강력 강조
        "highly detailed, seamless integration."
    )

    # 부자연스러운 손 모양 제외
    negative_prompt = (
        "bad anatomy, poorly drawn hands, missing fingers, extra fingers, mutated hands, " # 기괴한 손 차단
        "fused fingers, distorted proportions, alien hands, claw, unnatural grip, too many fingers, "
        "floating product, pasted look, unnatural lighting, lack of shadows, "
        "worst quality, text, watermark, ugly, plain background"
    )

    try:
        if image_path and os.path.exists(image_path):
            print("🖼️ 원본 이미지를 100% 보존하며 대본에 맞는 배경/인물을 합성합니다.")
            
            init_image = Image.open(image_path).convert("RGB")
            init_image = init_image.resize((512, 896))

            print("✂️ 제품 영역을 자동으로 분석하여 AI 보호막(마스크)을 생성 중입니다...")
            rmbg_result = remove(init_image)
            
            # 마스크 생성 (제품=검은색/보존, 배경=흰색/변경)
            alpha_channel = rmbg_result.getchannel('A')
            mask_image = ImageOps.invert(alpha_channel)

            # 마스크 영역의 기존 배경 제거
            # 기존 배경 잔상 방지
            pure_product_image = Image.new("RGB", init_image.size, (0, 0, 0))
            pure_product_image.paste(init_image, mask=alpha_channel)

            pipeline = AutoPipelineForInpainting.from_pretrained(
                "runwayml/stable-diffusion-inpainting", 
                torch_dtype=torch.float16,
                safety_checker=None
            ).to("cuda")

            # 이미지 합성
            image = pipeline(
                prompt=prompt, 
                negative_prompt=negative_prompt, 
                image=pure_product_image,  # 배경을 제거한 상품 이미지
                mask_image=mask_image, 
                strength=1.0,              # 배경 재생성 강도
                num_inference_steps=50,    # 배경 생성 50단계
                guidance_scale=8.5         # 프롬프트 반영 강도
            ).images[0]

        else:
            print("📝 원본 이미지가 없어 텍스트 대본만으로 새로운 이미지를 창조합니다.")
            pipeline = AutoPipelineForText2Image.from_pretrained(
                "runwayml/stable-diffusion-v1-5", 
                torch_dtype=torch.float16,
                safety_checker=None
            ).to("cuda")

            image = pipeline(
                prompt=prompt, 
                negative_prompt=negative_prompt, 
                width=512, 
                height=896, 
                guidance_scale=7.5
            ).images[0]

        image.save(output_path)
        print(f"✅ 제품 보존 합성 이미지 생성 완료: {output_path}")
        
        del pipeline
        torch.cuda.empty_cache()

        return output_path

    except Exception as e:
        raise Exception(f"로컬 GPU 합성 중 오류 발생: {e}")
