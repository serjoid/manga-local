# Inicia o ComfyUI do Intel AI Playground (PyTorch XPU) numa porta propria (8188),
# lendo os modelos de .\models e salvando em .\output.
# Nao altera nada da instalacao do AI Playground. Feche o AI Playground antes,
# para os dois nao disputarem a VRAM da Arc.
# Interface: http://127.0.0.1:8188   (Ctrl+C nesta janela para parar)
$ErrorActionPreference = 'Stop'
$aip   = "$env:LOCALAPPDATA\Programs\AI Playground\resources"
$comfy = "$aip\ComfyUI"
$here  = $PSScriptRoot

$env:PATH = "$comfy\.venv\Library\bin;$aip\portable-git\cmd;$env:PATH"
$env:PYTHONNOUSERSITE = 'true'
$env:PYTHONIOENCODING = 'utf-8'
$env:SYCL_ENABLE_DEFAULT_CONTEXTS = '1'
$env:SYCL_CACHE_PERSISTENT = '1'
$env:ONEAPI_DEVICE_SELECTOR = 'level_zero:*'

Set-Location $comfy
# O ComfyUI escreve avisos no stderr; no PowerShell 5.1 isso nao pode abortar o script.
$ErrorActionPreference = 'Continue'
& "$comfy\.venv\Scripts\python.exe" main.py `
    --port 8188 `
    --extra-model-paths-config "$here\extra_model_paths.yaml" `
    --output-directory "$here\output" `
    --reserve-vram 2.0 `
    --preview-method none
