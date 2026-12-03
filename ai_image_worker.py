"""블로그용 유료·로컬 이미지 생성"""
import os
import sys
import base64
import image_models

# 로컬 모델 캐시만 사용
os.environ.setdefault("HF_HUB_OFFLINE", "1")



def main(prompt, output, method='local', model=image_models.DEFAULT_MODEL):
    if method == 'paid':
        from openai import OpenAI
        from PIL import Image
        import io
        response = OpenAI(timeout=180, max_retries=0).images.generate(
            model=image_models.validate(model), prompt=prompt,
            size='1536x1024', quality='medium', n=1)
        Image.open(io.BytesIO(base64.b64decode(response.data[0].b64_json))).convert('RGB').save(output, format='PNG')
        return
    import torch
    from diffusers import AutoPipelineForText2Image
    cuda = torch.cuda.is_available()
    pipe = AutoPipelineForText2Image.from_pretrained(
        "runwayml/stable-diffusion-v1-5", torch_dtype=torch.float16 if cuda else torch.float32,
        local_files_only=True)
    pipe = pipe.to("cuda" if cuda else "cpu")
    image = pipe(prompt,
                 width=768, height=512, num_inference_steps=30 if cuda else 20, guidance_scale=7.0).images[0]
    image.save(output, format="PNG")


if __name__ == "__main__":
    try:
        main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else 'local',
             sys.argv[4] if len(sys.argv) > 4 else image_models.DEFAULT_MODEL)
    except Exception:
        sys.exit(1)
