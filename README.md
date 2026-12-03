# 콘텐츠 스튜디오

졸업프로젝트 최종 통합본입니다. 첫 화면에서 쇼츠 제작이나 블로그 작성을 선택합니다.

- 쇼츠 제작에서는 상품 정보로 대본·음성·이미지·세로 영상을 만듭니다.
- 블로그 작성에서는 키워드와 뉴스 원문을 찾고, 초안과 사진을 네이버 편집기에 옮깁니다.

## 실행

1. Windows에서 Python 3.10과 Google Chrome을 준비합니다. 서버를 실행할 Python에 `python -m pip install Pillow`로 Pillow를 설치합니다.
2. `.env.example`을 `.env`로 복사하고 사용할 API 키를 입력합니다. 쇼츠 대본에는 Gemini, 유료 이미지에는 OpenAI, 유료 영상에는 fal.ai 키가 필요합니다. 블로그 초안에 Groq를 쓰려면 `AI_PROVIDER=groq`와 `GROQ_API_KEY`를 설정합니다.
3. 쇼츠를 제작하려면 PowerShell에서 `powershell -ExecutionPolicy Bypass -File .\setup-shorts.ps1`을 실행합니다. 로컬 이미지와 영상 생성에는 쇼츠 가상환경에 GPU용 PyTorch, diffusers, transformers, accelerate와 해당 모델 파일이 필요합니다.
4. `start.cmd` 또는 `python server.py`로 서버를 켜고 `http://127.0.0.1:8765/`에 접속합니다.

네이버 편집기에 연결하려면 Node.js 설치 후 이 폴더에서 `npm install playwright-core`를 실행합니다. 소스의 `your_blog_id`를 사용할 블로그 아이디로 일괄 변경한 뒤 전용 Chrome에서 로그인합니다. API 키와 블로그 계정은 각자 로컬 환경에 설정합니다.
