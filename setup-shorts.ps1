$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$sourcePython = (Get-Command python).Source
$studioPython = Join-Path $PSScriptRoot '.shorts-venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $studioPython)) {
    & $sourcePython -m venv .shorts-venv
    if ($LASTEXITCODE -ne 0) { throw '쇼츠 Python 환경 생성 실패' }
}
& $studioPython -m pip install -r shorts-requirements.txt
if ($LASTEXITCODE -ne 0) { throw '쇼츠 라이브러리 설치 실패' }
$speechPython = Join-Path $PSScriptRoot '.tts-venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $speechPython)) {
    & $sourcePython -m venv .tts-venv
    if ($LASTEXITCODE -ne 0) { throw '대체 음성 환경 생성 실패' }
}
& $speechPython -m pip install 'gTTS>=2.5,<3'
if ($LASTEXITCODE -ne 0) { throw '대체 음성 라이브러리 설치 실패' }
Write-Output '쇼츠 실행 환경 준비 완료'
