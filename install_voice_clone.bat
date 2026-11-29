@echo off
rem Optional, experimental: Chatterbox voice cloning (about 4 GB with PyTorch).
rem Uses PyTorch built for CUDA 12.8 so RTX 50-series cards (like the 5060 Ti) work.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" ( echo Double-click "Start Stick Explainer.bat" first. & pause & exit /b 1 )
set PIPX=".venv\Scripts\python.exe" -m pip install
%PIPX% torch torchaudio --index-url https://download.pytorch.org/whl/cu128 || goto fail
rem chatterbox pins an older torch without RTX 50 support, so install it without its pins
%PIPX% chatterbox-tts --no-deps || goto fail
%PIPX% librosa s3tokenizer "transformers<4.50" "diffusers<0.31" resemble-perth conformer safetensors pykakasi omegaconf || goto fail
echo.
echo Voice cloning installed. In the Voice tab choose a sample, then pick "Cloned".
pause
exit /b 0
:fail
echo Install failed - see the messages above. The rest of the app still works without voice cloning.
pause
exit /b 1
