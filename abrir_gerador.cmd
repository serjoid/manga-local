@echo off
rem Duplo clique: abre o Gerador de Manga em http://127.0.0.1:8189
rem Fechar esta janela desliga o gerador e o ComfyUI (libera a VRAM da Arc).
title Gerador de Manga
set "PY=%LOCALAPPDATA%\Programs\AI Playground\resources\ComfyUI\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Nao achei o Python do AI Playground em:
  echo %PY%
  pause
  exit /b 1
)
"%PY%" "%~dp0app\servidor.py"
pause
