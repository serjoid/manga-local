# Manga Local — gerador de mangá offline para Intel Arc

**[English](#english) · [Português](#português)**

<p align="center">
  <img src="docs/exemplo_pagina_ia.jpg" width="420" alt="Example page / Página de exemplo">
  <img src="docs/exemplo_pagina_4.jpg" width="420" alt="Example page / Página de exemplo">
</p>

---

## English

A small, fully local manga page generator that runs on an **Intel Arc A770 16 GB**, with no CUDA and no cloud.
You pick a page layout, describe each panel (in Portuguese or English) and type the speech-bubble text. The app then:

1. **rewrites each description into a manga prompt** with a small local LLM (Qwen3-4B on the Arc via llama.cpp/Vulkan, with automatic fallback to the CPU);
2. **draws every panel** at the right aspect ratio with **NoobAI-XL 1.1** (SDXL/Illustrious family) + an ink-line LoRA, using the ComfyUI that ships with Intel AI Playground (PyTorch XPU);
3. **assembles the page** with borders and real speech bubbles (speech, thought, shout, narration) rendered with Pillow, so the text is always legible and can be in any language.

### Features
- Page layouts: full page, 2, 4 (wide/2/wide), 4 (grid) and 6 panels; Japanese right-to-left reading order.
- Per-panel options: characters, shot, emotion, effect/setting, free description, bubble text, type and position.
- **Character sheets** (fixed tags per character) to keep characters consistent across panels.
- **Fix a single panel**: click it on the page, then **Redo** (new composition) or **Fix** (same seed, keeps the composition and applies your edited description).
- **Drag speech bubbles** on the page to move them, pick their text size, and update them in under a second without re-rendering.
- **Chapter / PDF** tab: pick and reorder generated pages, add a title cover and export the chapter as a PDF.
- Shows the exact text the image model will read ("o modelo vai ler").
- One double-click launcher; closing the window shuts everything down and frees the VRAM (via a Windows Job Object).

### Performance (Arc A770 16 GB, i7-14700)
| Step | Time | VRAM |
|---|---|---|
| Panel (SDXL, 28 steps, model loaded) | 12–16 s | ~7–8 GB |
| First panel (includes model load) | 30–50 s | |
| LLM rewrite per panel (Arc / CPU) | ~0.5 s / ~4 s | ~3.2 GB |
| 4-panel page, end to end | ~1–2 min | peak ~11.5 GB total |

### Requirements
- Windows 11, Intel Arc GPU (tested on an A770 16 GB).
- [Intel AI Playground](https://github.com/intel/AI-Playground) installed, with its ComfyUI and llama.cpp backends. This project reuses its Python, PyTorch XPU, ComfyUI and `llama-server.exe` and **does not modify** the installation.

### Models (not included; download into `models/`)
| File | Size | Source | Folder |
|---|---|---|---|
| `NoobAI-XL-v1.1.safetensors` | 7.1 GB | [Laxhar/noobai-XL-1.1](https://huggingface.co/Laxhar/noobai-XL-1.1) | `models/checkpoints/` |
| `heavy-line.safetensors` | 0.2 GB | [aylan655/nai-lora-heavy-line](https://huggingface.co/aylan655/nai-lora-heavy-line) | `models/loras/` |
| `Qwen3-4B-Instruct-2507-Q4_K_M.gguf` | 2.5 GB | [unsloth/Qwen3-4B-Instruct-2507-GGUF](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF) | `models/llm/` |
| opus-mt-ROMANCE-en (config, spm, vocab, `pytorch_model.bin`) | 0.3 GB | [Helsinki-NLP/opus-mt-ROMANCE-en](https://huggingface.co/Helsinki-NLP/opus-mt-ROMANCE-en) | `models/tradutor/` |

The translator is optional: it is used when the LLM is off or unavailable. Each model has its own license; check it before using the outputs.

### Usage
1. Download the models (table above).
2. Close AI Playground so the two do not compete for VRAM.
3. Double-click **`abrir_gerador.cmd`**. The browser opens at http://127.0.0.1:8189 and the engines start in the background (about 30 s).
4. Pick a layout, fill in the panels and click **GERAR PÁGINA**. Results are saved in `output/paginas/<date-time>/`.

A sample action script for testing is in [`roteiros/`](roteiros/). Advanced/CLI usage (`gerar.py`, `iniciar_comfyui.ps1`) is described in [LEIA-ME.md](LEIA-ME.md) (Portuguese).

### Ports
8189 is the web app, 8188 is ComfyUI and 8190 is the LLM. Port 8080 is left untouched.

### Known limitations
- SDXL does not follow every detail of a character sheet; use **Redo** on the panels that come out wrong.
- The UI and code comments are in Portuguese.

---

## Português

Um gerador de páginas de mangá **100% local** para a **Intel Arc A770 16 GB**, sem CUDA e sem nuvem.
Você escolhe o layout da página, descreve cada quadro (em português mesmo) e escreve o texto do balão. O programa então:

1. **reescreve cada descrição como prompt de mangá** com um LLM pequeno local (Qwen3-4B na Arc via llama.cpp/Vulkan, voltando sozinho para a CPU se precisar);
2. **desenha cada quadro** na proporção certa com o **NoobAI-XL 1.1** (família SDXL/Illustrious) e um LoRA de traço de nanquim, usando o ComfyUI que vem no Intel AI Playground (PyTorch XPU);
3. **monta a página** com bordas e balões de verdade (fala, pensamento, grito, narração) desenhados com o Pillow. O texto sai sempre legível e com acentos.

### Funções
- Layouts: página inteira, 2, 4 (largo/2/largo), 4 em grade e 6 quadros; leitura japonesa (direita para a esquerda).
- Por quadro: personagens, enquadramento, emoção, efeito/cenário, descrição livre, texto, tipo e posição do balão.
- **Fichas de personagem** (tags fixas) para manter o visual entre os quadros.
- **Corrigir um quadro**: clique nele na página e use **Refazer** (outra composição) ou **Corrigir** (mesma seed: mantém a composição e aplica a descrição editada).
- **Arrastar os balões** na própria página, escolher o tamanho do texto e atualizar em menos de 1 s, sem gerar de novo.
- Aba **Capítulo / PDF**: escolha e ordene as páginas geradas, ponha uma capa com o título e exporte o capítulo em PDF.
- Mostra o texto exato que o modelo de imagem vai ler.
- Abre com dois cliques. Fechar a janela desliga tudo e libera a VRAM.

### Desempenho (Arc A770 16 GB, i7-14700)
| Etapa | Tempo | VRAM |
|---|---|---|
| Quadro (SDXL, 28 passos, modelo carregado) | 12–16 s | ~7–8 GB |
| Primeiro quadro (inclui carregar o modelo) | 30–50 s | |
| Reescrita pelo LLM por quadro (Arc / CPU) | ~0,5 s / ~4 s | ~3,2 GB |
| Página de 4 quadros, do início ao fim | ~1–2 min | pico total ~11,5 GB |

### Requisitos
- Windows 11 e GPU Intel Arc (testado numa A770 16 GB).
- [Intel AI Playground](https://github.com/intel/AI-Playground) instalado, com os backends ComfyUI e llama.cpp. Este projeto reaproveita o Python, o PyTorch XPU, o ComfyUI e o `llama-server.exe` dele, **sem alterar** a instalação.

### Modelos (não vêm no repositório; baixe para `models/`)
Veja a tabela da seção em inglês: NoobAI-XL 1.1 (7,1 GB), LoRA heavy-line (0,2 GB), Qwen3-4B Instruct Q4_K_M (2,5 GB) e o tradutor opus-mt-ROMANCE-en (0,3 GB, opcional). Cada modelo tem a própria licença; confira antes de usar as imagens.

### Como usar
1. Baixe os modelos.
2. Feche o AI Playground, para não disputar a VRAM.
3. Dê dois cliques em **`abrir_gerador.cmd`**. O navegador abre em http://127.0.0.1:8189 e os motores ligam em segundo plano (cerca de 30 s).
4. Escolha o layout, preencha os quadros e clique em **GERAR PÁGINA**. As páginas ficam em `output/paginas/<data-hora>/`.

Há um roteiro de ação para teste em [`roteiros/`](roteiros/). O uso avançado, pela linha de comando, e os resultados dos testes estão no [LEIA-ME.md](LEIA-ME.md).

### Limitações conhecidas
- O SDXL não segue todos os detalhes da ficha do personagem; use **Refazer** nos quadros que saírem errados.

---

License / Licença: [MIT](LICENSE) (code only; the models keep their own licenses / só o código; os modelos têm licenças próprias).
