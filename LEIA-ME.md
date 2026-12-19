# Mangá local na Arc A770 (NoobAI-XL 1.1 + ComfyUI do AI Playground)

## Gerador de mangá (o jeito fácil)
**Dê dois cliques em `abrir_gerador.cmd`.** Abre uma janela preta (não feche enquanto usa) e o navegador em http://127.0.0.1:8189. O motor (ComfyUI) liga sozinho em cerca de 30 s.

1. **Tipo de página:** página inteira, 2 quadros, 4 quadros (1 largo + 2 + 1 largo), 4 em grade ou 6 quadros. "Leitura japonesa" numera os quadros da direita para a esquerda.
2. **Cada quadro:** clique nos personagens, escolha enquadramento, emoção e efeito, escreva a descrição em português (frases curtas separadas por vírgula; ela é traduzida e convertida em tags, e a linha "o modelo vai ler" mostra o resultado) e o texto do balão (em português). Uma linha em branco no balão cria um segundo balão. Tipos de balão: fala, pensamento, grito e narração. A posição pode ser automática ou escolhida.
3. **Gerar página:** gera quadro por quadro (cerca de 13 a 18 s cada; o primeiro demora mais, cerca de 34 s, porque carrega o modelo) e monta a página com bordas e balões.
4. **Refazer** (em cada quadro): gera só aquele quadro de novo, com outra seed.
5. **Atualizar balões:** troca o texto e a posição dos balões em menos de 1 s, sem gerar as imagens de novo.
6. **Baixar PNG:** a página tem 1600×2300. Tudo fica em `output/paginas/<data-hora>/`: a `pagina.png`, os quadros sem balão (`quadro_N.png`) e o `projeto.json`. Em "abrir anterior…" você reabre um projeto antigo.
7. **Personagens:** cadastre as fichas na seção "Personagens"; elas ficam salvas em `personagens.json`.

Fechar a janela preta desliga o gerador e o ComfyUI e libera a VRAM. O botão "Desligar motor" libera a VRAM sem fechar.

### Corrigir um quadro ou um balão
- **Clique num quadro** da página (à direita): a ficha dele fica destacada na coluna da esquerda.
- **Refazer** gera o quadro de novo com outra seed (outra composição). **Corrigir** usa a mesma seed: edite a descrição e o quadro muda pouco, mantendo a composição.
- **Arraste um balão** na página para mudar de lugar; ele é redesenhado na hora. "voltar ao automático" (ao lado de Posição) desfaz o arrasto.
- **Tamanho do texto** do balão: pequeno, normal ou grande.

### Capítulo e PDF
Na aba **Capítulo / PDF**: dê um título, ponha as páginas na ordem (◀ ▶), tire (✕) ou acrescente (+) páginas e clique em **Exportar PDF**. O PDF fica em `output/capitulos/`, com uma capa simples se "com capa" estiver marcado. Depois de gerar uma página, o botão **+ Capítulo** a coloca no fim do capítulo. Clicar na miniatura abre a página para editar.

### Tradução automática
A descrição passa pelo tradutor `models/tradutor` (Helsinki-NLP/opus-mt-ROMANCE-en, 312 MB). Ele roda na CPU, leva uns 10 a 20 s para carregar na abertura e depois cerca de 0,1 s por frase. Em seguida, regras simples convertem a tradução em tags: "garota" vira 1girl, "terraço" vira rooftop, e os artigos são removidos. Texto já em inglês passa direto.

### IA que adapta a descrição (LLM)
Com a opção "Adaptar a descrição com IA" marcada (é o padrão), um LLM pequeno (Qwen3-4B Instruct, `models/llm`, 2,5 GB) reescreve cada descrição como prompt de mangá: ação, pose, câmera, cenário e clima. Ele usa os outros quadros só para manter o mesmo lugar e o mesmo clima. As tags da cena vão antes da ficha do personagem, e as 3 primeiras ganham reforço; assim o modelo segue a cena em vez de só desenhar o personagem.
- Roda na Arc com o llama-server do AI Playground (Vulkan, porta 8190; a 8080 continua livre para o arc-qwen-agent). Ocupa cerca de 3,2 GB de VRAM e leva cerca de 0,5 s por quadro. Somado ao NoobAI, o pico fica perto de 11,5 GB dos 16 GB.
- Se não subir na Arc, volta sozinho para a CPU (cerca de 4 s por quadro). O topo da tela mostra "IA de texto: pronta (Arc)" ou "(CPU)". Para forçar a CPU, defina a variável `MANGA_LLM_GPU=0` antes de abrir.
- Sem a opção marcada, ou se o LLM falhar, entra o tradutor simples.
- O ComfyUI abre com `--disable-all-custom-nodes`, porque o gerador só usa nós nativos. Isso evita que o Manager baixe dados no meio da geração, o que causou uma travada de 15 s.

### Teste com IA na Arc (19/12/2026, depois de reiniciar o PC)
Página de 4 quadros: 49 s no primeiro (o modelo de 7 GB ainda não estava no cache do Windows), depois 15,9 s, 12,7 s e 11,9 s. Cerca de 2 min no total, com pico de VRAM de 8,2 GB no ComfyUI mais 3,2 GB do LLM.

### Teste do gerador (19/12/2026)
Página de 4 quadros, gerada pela interface: 34,0 s, 17,9 s, 14,2 s e 13,3 s (cerca de 80 s no total). O pico de VRAM foi 8,1 GB.

---

## Capítulo inteiro a partir de um roteiro

Com o gerador aberto, um roteiro em `.json` (veja `roteiros/02_o_selo_partido.json`) vira um capítulo inteiro sozinho:

```
python gerar_roteiro.py roteiros/02_o_selo_partido.json
```

Ele cadastra os personagens novos do roteiro, gera todas as páginas, põe as páginas na aba **Capítulo / PDF** e exporta o PDF para `output/capitulos/`. Depois é só abrir as páginas na tela e corrigir os quadros que saíram errados. `--paginas 2,5` gera só algumas páginas; `--md` só escreve a versão legível do roteiro (`.md`). Teste (19/12/2026): 8 páginas e 33 quadros em 15 minutos.

## Uso avançado (linha de comando)

### Arquivos
- `models/checkpoints/NoobAI-XL-v1.1.safetensors`: 7,11 GB, do Hugging Face Laxhar/noobai-XL-1.1
- `models/loras/heavy-line.safetensors`: 0,20 GB, do Hugging Face aylan655/nai-lora-heavy-line (MIT). Deixa o traço com cara de nanquim.
- `iniciar_comfyui.ps1`: abre o ComfyUI do AI Playground (PyTorch XPU) na porta 8188, com estes modelos e saída em `output/`.
- `fluxos/manga_noobai_api.json`: o fluxo (checkpoint → LoRA → prompt → KSampler → imagem). Para abrir na interface, arraste o arquivo para http://127.0.0.1:8188.
- `gerar.py`: gera pela linha de comando, mede o tempo e o pico de VRAM e grava em `output/registro.csv`.
- `personagens.json`: as "fichas" de tags de cada personagem.

## Como usar
1. Feche o AI Playground, para não disputar a VRAM. Confira também se não há um llama-server na porta 8080 ocupando a Arc.
2. Numa janela do PowerShell, rode `.\iniciar_comfyui.ps1` e espere aparecer `To see the GUI go to: http://127.0.0.1:8188`.
3. Em outra janela, rode (com qualquer Python 3):
   - um quadro horizontal: `python gerar.py --modo quadro --personagem aiko --cena "close-up, surprised, rain" --seed 42`
   - uma página vertical com vários quadros: `python gerar.py --modo pagina --personagem aiko kenji --cena "rooftop, confrontation, wind" --seed 42`

## Configuração padrão
832×1216 (página) ou 1216×832 (quadro), Euler a, 28 passos, CFG 5,5, LoRA 0,6.
- Prompt positivo: `masterpiece, best quality, newest, absurdres, highres, monochrome, greyscale, manga, comic, screentone, halftone, ink, lineart`, depois as fichas, a cena e os balões.
- Prompt negativo: `nsfw, worst quality, old, early, low quality, lowres, ..., color, 3d, realistic, text`

## Dicas
- **Mesmo personagem em vários quadros:** use sempre a mesma ficha do `personagens.json`, com traços marcantes (cabelo, cicatriz, roupa), e a mesma `--seed`. Se ainda variar demais, o passo seguinte é um LoRA do personagem ou IP-Adapter.
- **Balões:** o modelo desenha balões, mas qualquer texto sai ilegível. Por isso o prompt pede balões vazios (`blank speech bubble`); as falas entram depois, num editor como o Krita.
- **Retícula:** `screentone` e `halftone` já vêm no prompt. Para mais textura, acrescente `crosshatching` ou `speed lines`.
- **Traço muito grosso ou muito fino:** ajuste com `--lora`, de 0 a 1.
- **Pouca VRAM, ou travamento:** em `iniciar_comfyui.ps1`, acrescente `--lowvram`. É a mesma opção que o AI Playground usa.

## Resultado do teste (19/12/2026, Arc A770 16 GB, sem --lowvram)
| Imagem | Tempo | Pico de VRAM |
|---|---|---|
| Página 832×1216 (1ª, inclui carregar o modelo) | 33,6 s | 8,0 GB |
| Quadro 1216×832 (2ª execução, recarrega) | 18,3 s | 8,3 GB |
| Quadro 1216×832 (modelo já carregado) | 12,7 s | 6,8 GB |

- A página saiu com vários quadros, retícula e balões, mas o modelo **inventa texto em pseudo-japonês** dentro dos balões, mesmo com `text` no negativo. Apague no Krita, ou gere quadros soltos e monte a página.
- O personagem se manteve (franja preta e pinta da Aiko, cabelo branco do Kenji), mas o modelo **não segue todos os detalhes**: deu uniforme de marinheiro ao Kenji e cabelo comprido à Aiko.
- Algumas seeds saem acinzentadas em vez de preto e branco puro (veja `manga_quadro_00001_.png`). Se acontecer, troque de seed ou acrescente `gray background` no negativo.
