"""Gerador de manga local: interface web simples ligada ao ComfyUI (NoobAI-XL na Arc).

Rode com o Python do ComfyUI do AI Playground (abrir_gerador.cmd faz isso).
Abre http://127.0.0.1:8189 . O ComfyUI (porta 8188) e ligado sozinho, sem janela,
e desligado quando este servidor fecha.

Fluxo: o usuario escolhe o layout da pagina (1, 2, 4 ou 6 quadros), preenche a
descricao e o balao de cada quadro; o servidor gera cada quadro no tamanho certo,
monta a pagina com bordas e desenha os baloes com o texto em portugues.
"""
import copy
import json
import math
import os
import random
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

RAIZ = Path(__file__).resolve().parent.parent
APP = RAIZ / "app"
SAIDA = RAIZ / "output" / "paginas"
FLUXO = RAIZ / "fluxos" / "manga_noobai_api.json"
FICHAS = RAIZ / "personagens.json"
COMFY_URL = "http://127.0.0.1:8188"
PORTA = 8189

AIP = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "AI Playground" / "resources"
COMFY_DIR = AIP / "ComfyUI"
COMFY_PY = COMFY_DIR / ".venv" / "Scripts" / "python.exe"

# ---------------------------------------------------------------- prompts
QUALIDADE = "masterpiece, best quality, newest, absurdres, highres"
ESTILO = "monochrome, greyscale, manga, screentone, halftone, ink, lineart"
NEGATIVO = ("nsfw, worst quality, old, early, low quality, lowres, signature, username, logo, "
            "artist name, watermark, bad hands, mutated hands, extra digits, color, colorful, 3d, "
            "realistic, text, english text, speech bubble, multiple panels, comic panels, border, "
            "frame, multiple views")

ENQUADRAMENTOS = {
    "automático": "",
    "close-up do rosto": "close-up, face focus",
    "busto": "upper body, portrait",
    "da cintura pra cima": "cowboy shot",
    "corpo inteiro": "full body",
    "plano geral / cenário": "wide shot, scenery, from afar",
    "visto de cima": "from above",
    "visto de baixo (dramático)": "from below, dramatic angle",
    "de costas": "from behind",
    "detalhe (mãos, objeto)": "close-up, hand focus",
}
EMOCOES = {
    "—": "",
    "neutro": "expressionless",
    "feliz": "smile, happy",
    "rindo": "laughing, open mouth, closed eyes",
    "bravo": "angry, furrowed brow, clenched teeth",
    "triste": "sad, tears",
    "surpreso": "surprised, wide-eyed, open mouth",
    "assustado": "scared, sweat, shaded face",
    "determinado": "determined, serious, intense eyes",
    "envergonhado": "blush, embarrassed, looking away",
}
EFEITOS = {
    "—": "",
    "linhas de velocidade": "speed lines, motion lines, motion blur",
    "linhas de foco/impacto": "emphasis lines, focus lines",
    "chuva": "rain, wet",
    "noite": "night, dark, moon",
    "fundo preto": "black background, dark background",
    "fundo branco": "simple background, white background",
    "brilho/flores (shoujo)": "sparkle, flowers, bokeh",
    "rua/cidade": "city, street, buildings",
    "escola/sala de aula": "school, classroom, indoors",
    "luta/ação": "fighting, action, dynamic pose, debris, impact",
}
TIPOS_BALAO = ["fala", "pensamento", "grito", "narração"]
POSICOES = ["automática", "sup-dir", "sup-esq", "sup-centro", "inf-dir", "inf-esq"]

# ---------------------------------------------------------------- pagina
PAG_W, PAG_H, MARG, VAO = 1600, 2300, 70, 30
LAYOUTS = {  # quantidade de quadros em cada linha, de cima para baixo
    "1": [1],
    "2": [1, 1],
    "4": [1, 2, 1],
    "4g": [2, 2],
    "6": [2, 2, 2],
}
BUCKETS = [(1024, 1024), (1152, 896), (896, 1152), (1216, 832), (832, 1216),
           (1344, 768), (768, 1344), (1536, 640), (640, 1536)]
FONTE = "C:/Windows/Fonts/comicbd.ttf"


def retangulos(layout, rtl):
    linhas = LAYOUTS[layout]
    h = (PAG_H - 2 * MARG - (len(linhas) - 1) * VAO) / len(linhas)
    rects = []
    for i, cols in enumerate(linhas):
        y0 = MARG + i * (h + VAO)
        w = (PAG_W - 2 * MARG - (cols - 1) * VAO) / cols
        linha = [(int(MARG + j * (w + VAO)), int(y0), int(MARG + j * (w + VAO) + w), int(y0 + h))
                 for j in range(cols)]
        if rtl:
            linha.reverse()
        rects += linha
    return rects


def bucket(w, h):
    alvo = math.log(w / h)
    return min(BUCKETS, key=lambda b: abs(math.log(b[0] / b[1]) - alvo))


# ---------------------------------------------------------------- ComfyUI
proc_comfy = None
estado_motor = {"estado": "desligado", "erro": ""}
LOCK_GPU = threading.Lock()


def http(metodo, caminho, corpo=None, timeout=30, bruto=False):
    dados = json.dumps(corpo).encode() if corpo is not None else None
    req = urllib.request.Request(COMFY_URL + caminho, data=dados, method=metodo,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        conteudo = r.read()
    return conteudo if bruto else json.loads(conteudo or b"{}")


def comfy_ok():
    try:
        http("GET", "/system_stats", timeout=2)
        return True
    except Exception:
        return False


_job = None


def amarrar_ao_servidor(proc):
    """Poe o ComfyUI num Job Object do Windows: se esta janela for fechada no X,
    o Windows encerra o ComfyUI junto e a VRAM da Arc nao fica presa."""
    global _job
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.OpenProcess.restype = wintypes.HANDLE
        if _job is None:
            _job = k32.CreateJobObjectW(None, None)

            class LIMITES(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                            ("SchedulingClass", wintypes.DWORD)]

            class IO(ctypes.Structure):
                _fields_ = [(n, ctypes.c_uint64) for n in ("r", "w", "o", "rb", "wb", "ob")]

            class ESTENDIDO(ctypes.Structure):
                _fields_ = [("Basic", LIMITES), ("Io", IO), ("ProcessMemoryLimit", ctypes.c_size_t),
                            ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                            ("PeakJobMemoryUsed", ctypes.c_size_t)]

            info = ESTENDIDO()
            info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            k32.SetInformationJobObject(wintypes.HANDLE(_job), 9, ctypes.byref(info), ctypes.sizeof(info))
        h = k32.OpenProcess(0x0101, False, proc.pid)  # PROCESS_TERMINATE | PROCESS_SET_QUOTA
        k32.AssignProcessToJobObject(wintypes.HANDLE(_job), wintypes.HANDLE(h))
    except Exception as e:  # noqa: BLE001
        print("Aviso: não consegui amarrar o ComfyUI a esta janela:", e)


def ligar_comfy():
    global proc_comfy
    if comfy_ok():
        estado_motor.update(estado="pronto", erro="")
        return
    estado_motor.update(estado="ligando", erro="")
    env = dict(os.environ)
    env["PATH"] = f"{COMFY_DIR / '.venv' / 'Library' / 'bin'};{AIP / 'portable-git' / 'cmd'};{env.get('PATH', '')}"
    env.update(PYTHONNOUSERSITE="true", PYTHONIOENCODING="utf-8", SYCL_ENABLE_DEFAULT_CONTEXTS="1",
               SYCL_CACHE_PERSISTENT="1", ONEAPI_DEVICE_SELECTOR="level_zero:*")
    log = open(RAIZ / "output" / "comfyui.log", "w", encoding="utf-8", errors="replace")
    proc_comfy = subprocess.Popen(
        [str(COMFY_PY), "main.py", "--port", "8188",
         "--extra-model-paths-config", str(RAIZ / "extra_model_paths.yaml"),
         "--output-directory", str(RAIZ / "output"),
         "--reserve-vram", "2.0", "--preview-method", "none",
         "--disable-all-custom-nodes"],  # o gerador so usa nos nativos; evita o Manager baixando dados
        cwd=str(COMFY_DIR), env=env, stdout=log, stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    amarrar_ao_servidor(proc_comfy)
    for _ in range(240):
        if comfy_ok():
            estado_motor.update(estado="pronto")
            return
        if proc_comfy.poll() is not None:
            break
        time.sleep(1)
    estado_motor.update(estado="erro", erro="O ComfyUI não subiu. Veja output\\comfyui.log")


def desligar_comfy():
    global proc_comfy
    if proc_comfy and proc_comfy.poll() is None:
        proc_comfy.terminate()
        try:
            proc_comfy.wait(15)
        except Exception:
            proc_comfy.kill()
    proc_comfy = None
    estado_motor.update(estado="desligado", erro="")


def vram_gb():
    try:
        d = http("GET", "/system_stats", timeout=3)["devices"][0]
        return (d["vram_total"] - d["vram_free"]) / 1024**3
    except Exception:
        return 0.0


def carregar_fichas():
    dados = json.loads(FICHAS.read_text(encoding="utf-8"))
    return {k: v for k, v in dados.items() if not k.startswith("_")}


# ---------------------------------------------------------------- adaptacao da descricao
# 1) traduz portugues -> ingles na CPU (opus-mt-ROMANCE-en, models/tradutor)
# 2) converte a frase em tags no estilo Danbooru, que o NoobAI entende melhor
TRADUTOR_DIR = RAIZ / "models" / "tradutor"
_trad = {"tok": None, "modelo": None}
_trad_lock = threading.Lock()
_cache_adaptar = {}

PALAVRAS_PT = re.compile(r"[ãõçáéíóúâêôà]|\b(de|da|do|na|no|nas|nos|com|um|uma|uns|umas|e|em|para|pra|"
                         r"olhando|segurando|correndo|garota|garoto|menina|menino|chuva|noite|escola|"
                         r"cabelo|rosto|mão|mãos|céu|rua|sala|sentado|sentada|em pé)\b", re.I)

# troca de palavras/expressoes em ingles por tags que o modelo conhece
TAGS = [
    (r"\b(two|2) girls\b", "2girls"), (r"\b(two|2) boys\b", "2boys"),
    (r"\b(three|3) girls\b", "3girls"), (r"\b(three|3) boys\b", "3boys"),
    (r"\b(a |one )?(young )?(girl|woman|lady)\b", "1girl"), (r"\b(a |one )?(young )?(boy|man|guy)\b", "1boy"),
    (r"\bschool terrace\b|\bterrace of the school\b|\bschool roof\b|\bterrace\b", "rooftop"),
    (r"\blooking (up )?at the sky\b", "looking up, sky"), (r"\blooking at (the )?(camera|viewer|reader)\b", "looking at viewer"),
    (r"\bfull moon night\b", "night, full moon"), (r"\bmoonlit\b", "moonlight"),
    (r"\bpunch(es|ing)?\b", "punching"), (r"\bkick(s|ing)?\b", "kicking"),
    (r"\bcry(ing)?\b", "crying, tears"), (r"\bsmil(e|es|ing)\b", "smile"),
    (r"\bsword\b", "holding sword, katana"), (r"\bclassroom\b", "classroom, school desk"),
]
ARTIGOS = re.compile(r"\b(the|a|an|his|her|their|its)\s+", re.I)


def traduzir(textos):
    with _trad_lock:
        if _trad["modelo"] is None:
            from transformers import MarianMTModel, MarianTokenizer
            _trad["tok"] = MarianTokenizer.from_pretrained(str(TRADUTOR_DIR))
            _trad["modelo"] = MarianMTModel.from_pretrained(str(TRADUTOR_DIR)).eval()
        import torch
        tok, modelo = _trad["tok"], _trad["modelo"]
        with torch.no_grad():
            saida = modelo.generate(**tok(textos, return_tensors="pt", padding=True),
                                    max_new_tokens=120, num_beams=4)
        return tok.batch_decode(saida, skip_special_tokens=True)


def adaptar(descricao):
    """Descricao livre (portugues ou ingles) -> tags em ingles. Fica em cache."""
    chave = texto = " ".join(descricao.split())
    if not texto:
        return ""
    if chave in _cache_adaptar:
        return _cache_adaptar[chave]
    if PALAVRAS_PT.search(texto) and TRADUTOR_DIR.exists():
        # traduz cada trecho separado por virgula/ponto, para nao misturar ideias
        trechos = [t.strip() for t in re.split(r"[,;.\n]+", texto) if t.strip()]
        try:
            texto = ", ".join(traduzir(trechos))
        except Exception as e:  # noqa: BLE001
            print("Aviso: tradução falhou, usando o texto original:", e)
    t = texto.lower().rstrip(".")
    t = re.sub(r"\s+(and|with|while)\s+", ", ", t)
    t = ARTIGOS.sub("", t)
    for padrao, troca in TAGS:
        t = re.sub(padrao, troca, t)
    tags = [x.strip(" .") for x in t.split(",")]
    resultado = ", ".join(dict.fromkeys(x for x in tags if x))
    _cache_adaptar[chave] = resultado
    return resultado


# ---------------------------------------------------------------- LLM (reescreve a cena)
# Qwen3-4B Instruct na CPU, pelo llama-server do AI Playground, na porta 8190
# (a 8080 e do arc-qwen-agent). --device none: nada vai para a Arc.
LLAMA_EXE = AIP / "LlamaCPP" / "llama-cpp" / "llama-server.exe"
LLM_GGUF = RAIZ / "models" / "llm" / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
LLM_URL = "http://127.0.0.1:8190"
proc_llm = None
estado_llm = {"estado": "desligado", "onde": ""}
_cache_llm = {}

SISTEMA_LLM = """You write prompts for NoobAI-XL, an anime image model that understands Danbooru tags.
You get ONE manga panel: a description (usually in Portuguese), the characters in it, and optional shot/emotion/effect hints.
Answer with ONE line of 10 to 22 comma-separated English Danbooru-style tags that describe the SCENE:
- start with the people count tag (1girl, 1boy, 2girls, 1girl 1boy, multiple boys, or no humans);
- then the main action and pose, most important first; then props, setting, camera angle, lighting, weather, mood;
- use real Danbooru tags (e.g. running, holding umbrella, from below, rooftop, night, rain, dutch angle, motion lines);
- do NOT describe the characters' hair, eyes or clothes (that is added separately), do NOT write names;
- no sentences, no quality tags, no color words, no explanations, no quotes.
You may also get the other panels of the page: use them ONLY to keep the same place, time and weather.
NEVER copy actions, objects, people or camera angles from other panels into this one."""


def llm_ok():
    try:
        with urllib.request.urlopen(LLM_URL + "/health", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


# padrao: LLM na Arc (Vulkan, ~3,2 GB de VRAM, ~0,5 s por quadro). MANGA_LLM_GPU=0 forca a CPU (~4 s).
LLM_NA_GPU = os.environ.get("MANGA_LLM_GPU", "1") == "1"


def ligar_llm():
    """Liga o LLM na Arc; se nao subir, tenta de novo na CPU."""
    global proc_llm
    if not (LLAMA_EXE.exists() and LLM_GGUF.exists()):
        estado_llm.update(estado="ausente", onde="")
        return
    if llm_ok():
        estado_llm["estado"] = "pronto"
        return
    for na_gpu in ([True, False] if LLM_NA_GPU else [False]):
        estado_llm.update(estado="ligando", onde="Arc" if na_gpu else "CPU")
        log = open(RAIZ / "output" / "llm.log", "w", encoding="utf-8", errors="replace")
        proc_llm = subprocess.Popen(
            [str(LLAMA_EXE), "-m", str(LLM_GGUF), "--host", "127.0.0.1", "--port", "8190",
             *(["--device", "Vulkan0", "-ngl", "99"] if na_gpu else ["--device", "none", "-ngl", "0"]),
             "-c", "4096", "-t", "8", "--no-webui"],
            stdout=log, stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        amarrar_ao_servidor(proc_llm)
        for _ in range(120):
            if llm_ok():
                estado_llm["estado"] = "pronto"
                return
            if proc_llm.poll() is not None:
                break
            time.sleep(1)
        if proc_llm.poll() is None:
            proc_llm.terminate()
        print(f"Aviso: o LLM não subiu na {estado_llm['onde']}; veja output\\llm.log")
    estado_llm["estado"] = "erro"


def desligar_llm():
    global proc_llm
    if proc_llm and proc_llm.poll() is None:
        proc_llm.terminate()
    proc_llm = None
    estado_llm["estado"] = "desligado"


def reescrever_cena(p, contexto=()):
    """Pede ao LLM as tags da cena. Devolve None se o LLM nao estiver pronto."""
    desc = " ".join(p.get("descricao", "").split())
    if not desc or estado_llm["estado"] != "pronto":
        return None
    chave = (desc, tuple(p.get("personagens", [])), p.get("enquadramento"), p.get("emocao"), p.get("efeito"))
    if chave in _cache_llm:
        return _cache_llm[chave]
    dicas = [f"{k}: {v}" for k, v in (("shot", ENQUADRAMENTOS.get(p.get("enquadramento", ""), "")),
                                      ("emotion", EMOCOES.get(p.get("emocao", ""), "")),
                                      ("effect", EFEITOS.get(p.get("efeito", ""), ""))) if v]
    fichas = carregar_fichas()
    pessoas = [f"{n} ({fichas[n].split(',')[0].strip()})" for n in p.get("personagens", []) if n in fichas]
    msg = (f"Panel description: {desc}\n"
           f"Characters in this panel: {', '.join(pessoas) or 'none'}\n"
           + (f"Hints: {'; '.join(dicas)}\n" if dicas else "")
           + (f"Other panels (context only, do not copy their content): {' | '.join(c for c in contexto if c)}\n" if any(contexto) else ""))
    corpo = {"messages": [{"role": "system", "content": SISTEMA_LLM}, {"role": "user", "content": msg}],
             "temperature": 0.3, "max_tokens": 120}
    try:
        req = urllib.request.Request(LLM_URL + "/v1/chat/completions", data=json.dumps(corpo).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            texto = json.loads(r.read())["choices"][0]["message"]["content"]
    except Exception as e:  # noqa: BLE001
        print("Aviso: LLM falhou, usando a tradução simples:", e)
        return None
    linha = next((l for l in texto.strip().splitlines() if l.strip()), "")
    linha = re.sub(r"^(tags?|prompt)\s*:\s*", "", linha.strip(), flags=re.I).strip(" .\"'`")
    linha = re.sub(r"\b(\d(?:girl|boy)s?)\s+(?=\d(?:girl|boy))", r"\1, ", linha)  # "1girl 1boy" -> "1girl, 1boy"
    linha = re.sub(r"\b(0|zero)\s*(humans?|people|persons?)\b", "no humans", linha, flags=re.I)
    tags = [t.strip().lower() for t in linha.split(",") if t.strip()]
    nomes = {n.lower() for n in fichas}
    tags = [t for t in tags if t not in nomes]
    resultado = ", ".join(dict.fromkeys(tags))
    if resultado:
        _cache_llm[chave] = resultado
    return resultado or None


def descricao_para_tags(p, usar_llm=True, contexto=()):
    """Tenta o LLM; se nao der, cai para tradutor + regras."""
    if usar_llm:
        r = reescrever_cena(p, contexto)
        if r:
            return r, "ia"
    return adaptar(p.get("descricao", "")), "tradutor"


_cache_fichas = {}
SISTEMA_FICHA = """Convert a character appearance description (usually in Portuguese) into ONE line of
comma-separated English Danbooru tags for an anime image model. Start with 1girl or 1boy.
Describe only appearance: hair (length, color, style), eyes, face marks, body, clothes, accessories, weapon.
English only: translate every Portuguese word. No names, no actions, no background, no quality tags, no explanations.
Portuguese hints: rabo de cavalo = ponytail, franja = bangs, trança = braid, coque = hair bun,
cicatriz = scar, tapa-olho = eyepatch, armadura = armor, capa = cape, chapéu de bruxa = witch hat.
Gender: samurai, guerreiro, menino, garoto, homem, rapaz, velho, rei, cavaleiro or masculine words -> 1boy;
menina, garota, mulher, guerreira, bruxa, maga, rainha, princesa or feminine words -> 1girl."""


def ficha_por_llm(texto):
    if estado_llm["estado"] != "pronto":
        return None
    exemplo = [{"role": "user", "content": "menino de cabelo azul arrepiado, olhos dourados, cachecol vermelho e luvas"},
               {"role": "assistant", "content": "1boy, blue hair, spiked hair, yellow eyes, red scarf, gloves"}]
    corpo = {"messages": [{"role": "system", "content": SISTEMA_FICHA}, *exemplo,
                          {"role": "user", "content": texto}],
             "temperature": 0.2, "max_tokens": 100}
    try:
        req = urllib.request.Request(LLM_URL + "/v1/chat/completions", data=json.dumps(corpo).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            linha = json.loads(r.read())["choices"][0]["message"]["content"].strip().splitlines()[0]
    except Exception:  # noqa: BLE001
        return None
    tags = [t.strip(" .\"'`").lower() for t in linha.split(",") if t.strip()]
    return ", ".join(dict.fromkeys(t for t in tags if t)) or None


def ficha_en(nome, texto):
    """Ficha escrita em portugues vira tags em ingles (pela IA ou pelo tradutor); em ingles, passa direto."""
    if PALAVRAS_PT.search(texto):
        if texto not in _cache_fichas:
            r = ficha_por_llm(texto)
            if r:
                _cache_fichas[texto] = r
        texto = _cache_fichas.get(texto) or adaptar(texto)
        if nome.lower() not in texto.lower():
            texto = f"{nome}, {texto}"
    return texto


def montar_prompt(p, fichas, usar_llm=True, contexto=()):
    desc, origem = descricao_para_tags(p, usar_llm, contexto)
    p["descricao_en"] = desc
    p["origem_tags"] = origem
    cena = [t.strip() for t in desc.split(",") if t.strip()]
    contagem = [t for t in cena if re.fullmatch(r"\d\+?(girl|boy)s?|no humans|multiple (girls|boys)|solo", t)]
    acao = [t for t in cena if t not in contagem]
    # a cena vem ANTES da ficha do personagem: o modelo da mais peso ao comeco do prompt,
    # e as 3 primeiras tags da acao ganham um reforco
    acao = [f"({t}:1.15)" if i < 3 else t for i, t in enumerate(acao)]
    partes = [QUALIDADE, ESTILO, ", ".join(contagem), ", ".join(acao)]
    partes += [ficha_en(n, fichas[n]) for n in p.get("personagens", []) if n in fichas]
    partes += [ENQUADRAMENTOS.get(p.get("enquadramento", ""), ""),
               EMOCOES.get(p.get("emocao", ""), ""),
               EFEITOS.get(p.get("efeito", ""), "")]
    if not p.get("personagens") and not re.search(r"\d(girl|boy)s?\b", desc):
        partes.append("no humans" if p.get("enquadramento") == "plano geral / cenário" else "")
    # junta tudo sem repetir tags
    tags = [x.strip() for x in ", ".join(x for x in partes if x).split(",")]
    return ", ".join(dict.fromkeys(x for x in tags if x))


def gerar_imagem(prompt, w, h, seed, config):
    fluxo = json.loads(FLUXO.read_text(encoding="utf-8"))
    fluxo["6"]["inputs"]["text"] = prompt
    fluxo["7"]["inputs"]["text"] = NEGATIVO
    fluxo["5"]["inputs"].update(width=w, height=h, batch_size=1)
    lora = float(config.get("lora", 0.6))
    fluxo["10"]["inputs"].update(strength_model=lora, strength_clip=lora)
    fluxo["3"]["inputs"].update(seed=seed, steps=int(config.get("passos", 28)),
                                cfg=float(config.get("cfg", 5.5)))
    fluxo["9"]["inputs"]["filename_prefix"] = "gerador/quadro"

    pico = [vram_gb()]
    parar = threading.Event()

    def amostrar():
        while not parar.is_set():
            pico[0] = max(pico[0], vram_gb())
            parar.wait(0.7)

    t = threading.Thread(target=amostrar, daemon=True)
    t.start()
    inicio = time.perf_counter()
    try:
        pid = http("POST", "/prompt", {"prompt": fluxo}, timeout=120)["prompt_id"]
        # o ComfyUI as vezes demora a responder (carregando o modelo, disco frio):
        # falhas passageiras nao derrubam a geracao; desiste so depois de 10 min
        limite = time.monotonic() + 600
        while True:
            try:
                hist = http("GET", f"/history/{pid}", timeout=60)
                if pid in hist:
                    break
            except (OSError, TimeoutError) as e:
                if time.monotonic() > limite:
                    raise RuntimeError(f"o ComfyUI parou de responder ({e})") from e
            if time.monotonic() > limite:
                raise RuntimeError("o quadro demorou mais de 10 minutos")
            time.sleep(0.5)
    finally:
        parar.set()
        t.join()
    seg = time.perf_counter() - inicio
    st = hist[pid].get("status", {})
    if st.get("status_str") == "error":
        raise RuntimeError(json.dumps(st.get("messages"), ensure_ascii=False)[:600])
    img = next(i for n in hist[pid]["outputs"].values() for i in n.get("images", []))
    q = urllib.parse.urlencode({"filename": img["filename"], "subfolder": img["subfolder"], "type": img["type"]})
    bruto = http("GET", f"/view?{q}", timeout=60, bruto=True)
    return Image.open(BytesIO(bruto)).convert("RGB"), seg, pico[0]


# ---------------------------------------------------------------- baloes
def fonte(tam):
    try:
        return ImageFont.truetype(FONTE, tam)
    except OSError:
        return ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", tam)


def quebrar(texto, f, larg_max, d):
    linhas = []
    for par in texto.split("\n"):
        atual = ""
        for palavra in par.split():
            t = f"{atual} {palavra}".strip()
            if not atual or d.textlength(t, font=f) <= larg_max:
                atual = t
            else:
                linhas.append(atual)
                atual = palavra
        if atual:
            linhas.append(atual)
    return "\n".join(linhas)


def desenhar_balao(pagina, rect, texto, tipo, pos, xy=None, escala=1.0, ocupados=()):
    """Desenha um balao dentro do retangulo do quadro (coordenadas da pagina).
    xy = centro escolhido pelo usuario (fracao do quadro, 0..1); escala = tamanho do texto.
    Devolve a caixa do balao em coordenadas da pagina."""
    x0, y0, x1, y1 = rect
    pw, ph = x1 - x0, y1 - y0
    d = ImageDraw.Draw(pagina)
    margem = 32

    # tamanho da fonte: comeca grande e diminui ate caber
    for tam in range(int(40 * escala), max(int(19 * escala), 12), -2):
        f = fonte(tam)
        corpo = quebrar(texto, f, min(pw * 0.45 * max(escala, 1), 470 * escala), d)
        bx0, by0, bx1, by1 = d.multiline_textbbox((0, 0), corpo, font=f, spacing=6, align="center")
        tw, th = bx1 - bx0, by1 - by0
        if tipo == "narração":
            bw, bh = tw + 40, th + 32
        else:
            fator = {"grito": 1.25, "pensamento": 1.2}.get(tipo, 1.0)
            bw, bh = (tw * 1.42 + 44) * fator, (th * 1.5 + 44) * fator
        if bw <= pw - 2 * margem and bh <= ph * 0.62:
            break
    bw, bh = int(bw), int(bh)

    vert, horiz = pos.split("-")
    if tipo == "narração":
        margem = 0  # caixa de narracao encosta na borda do quadro
    bx = {"esq": margem, "dir": pw - margem - bw, "centro": (pw - bw) // 2}[horiz]
    by = margem if vert == "sup" else ph - margem - bh
    if xy:  # posicao arrastada pelo usuario
        bw, bh = min(bw, pw), min(bh, ph)
        bx = int(min(max(float(xy[0]) * pw - bw / 2, 0), pw - bw))
        by = int(min(max(float(xy[1]) * ph - bh / 2, 0), ph - bh))
        vert = "sup" if by + bh / 2 < ph / 2 else "inf"
    else:
        # nao cobre um balao ja desenhado no mesmo quadro: desce (ou sobe) ate ficar livre
        for _ in range(len(ocupados)):
            bate = [o for o in ocupados if bx < o[2] - x0 and o[0] - x0 < bx + bw and by < o[3] - y0 and o[1] - y0 < by + bh]
            if not bate:
                break
            if vert == "sup":
                by = min(max(o[3] - y0 for o in bate) + 14, ph - bh)
            else:
                by = max(min(o[1] - y0 for o in bate) - 14 - bh, 0)

    mascara = Image.new("L", (pw, ph), 0)
    m = ImageDraw.Draw(mascara)
    cx, cy = bx + bw / 2, by + bh / 2
    a, b = bw / 2, bh / 2
    alvo = (pw * 0.5 + (cx - pw * 0.5) * 0.35, ph * (0.62 if vert == "sup" else 0.38))

    if tipo == "narração":
        m.rectangle([bx, by, bx + bw, by + bh], fill=255)
    elif tipo == "grito":
        pontos = []
        n = 22
        for k in range(n * 2):
            ang = math.pi * k / n
            r = 1.0 if k % 2 == 0 else 0.80
            pontos.append((cx + a * r * math.cos(ang), cy + b * r * math.sin(ang)))
        m.polygon(pontos, fill=255)
        m.ellipse([cx - a * 0.8, cy - b * 0.8, cx + a * 0.8, cy + b * 0.8], fill=255)
    elif tipo == "pensamento":
        # nuvem: elipse menor + bolinhas no contorno, tudo dentro da caixa do balao
        rb = min(a, b) * 0.2
        ia, ib = a - rb, b - rb
        m.ellipse([cx - ia, cy - ib, cx + ia, cy + ib], fill=255)
        n = 14
        for k in range(n):
            ang = 2 * math.pi * k / n
            m.ellipse([cx + ia * math.cos(ang) - rb, cy + ib * math.sin(ang) - rb,
                       cx + ia * math.cos(ang) + rb, cy + ib * math.sin(ang) + rb], fill=255)
    else:
        m.ellipse([bx, by, bx + bw, by + bh], fill=255)

    # rabicho apontando para o centro do quadro
    dx, dy = alvo[0] - cx, alvo[1] - cy
    dist = math.hypot(dx, dy) or 1
    dx, dy = dx / dist, dy / dist
    r_borda = 1 / math.sqrt((dx / a) ** 2 + (dy / b) ** 2)
    comp = min(bh * 0.55, max(dist - r_borda, 0))
    if tipo in ("fala", "grito") and comp > 10:
        base = min(a, b) * 0.30
        px, py = -dy, dx
        bc = (cx + dx * r_borda * 0.75, cy + dy * r_borda * 0.75)
        ponta = (cx + dx * (r_borda + comp), cy + dy * (r_borda + comp))
        m.polygon([(bc[0] + px * base, bc[1] + py * base), (bc[0] - px * base, bc[1] - py * base), ponta],
                  fill=255)
    elif tipo == "pensamento" and comp > 10:
        for k, frac in enumerate((0.25, 0.6, 0.95)):
            rr = min(a, b) * (0.16 - k * 0.04)
            px_, py_ = cx + dx * (r_borda + comp * frac + rr), cy + dy * (r_borda + comp * frac + rr)
            m.ellipse([px_ - rr, py_ - rr, px_ + rr, py_ + rr], fill=255)

    # contorno preto = mascara dilatada; recorta a regiao do balao para o filtro ser rapido
    caixa = mascara.getbbox()
    if not caixa:
        return None
    caixa = (max(caixa[0] - 8, 0), max(caixa[1] - 8, 0), min(caixa[2] + 8, pw), min(caixa[3] + 8, ph))
    recorte = mascara.crop(caixa)
    contorno = recorte.filter(ImageFilter.MaxFilter(7))
    destino = (x0 + caixa[0], y0 + caixa[1])
    pagina.paste((0, 0, 0), destino, contorno)
    pagina.paste((255, 255, 255), destino, recorte)
    d.multiline_text((x0 + cx, y0 + cy), corpo, font=f, fill=(0, 0, 0), anchor="mm",
                     align="center", spacing=6)
    return [x0 + bx, y0 + by, x0 + bx + bw, y0 + by + bh]


def posicoes_baloes(pos, n, rtl):
    if pos == "automática":
        pos = "sup-dir" if rtl else "sup-esq"
    oposto = {"sup-dir": "sup-esq", "sup-esq": "sup-dir", "sup-centro": "inf-centro",
              "inf-dir": "inf-esq", "inf-esq": "inf-dir"}
    seq = [pos, oposto.get(pos, "sup-esq")]
    seq += [p for p in ("inf-esq", "inf-dir", "sup-centro") if p not in seq]
    return [seq[i % len(seq)] for i in range(n)]


def gravar_png(img, destino):
    """Grava num arquivo temporario e troca, com novas tentativas (falhas passageiras de disco/antivirus)."""
    buf = BytesIO()
    img.save(buf, format="PNG")
    tmp = destino.with_suffix(".tmp")
    for tentativa in range(5):
        try:
            tmp.write_bytes(buf.getvalue())
            os.replace(tmp, destino)
            return
        except OSError:
            if tentativa == 4:
                raise
            time.sleep(0.5)


def montar_pagina(proj):
    pasta = SAIDA / proj["id"]
    pagina = Image.new("RGB", (PAG_W, PAG_H), (255, 255, 255))
    d = ImageDraw.Draw(pagina)
    rects = retangulos(proj["layout"], proj["rtl"])
    caixas = []
    for i, (rect, p) in enumerate(zip(rects, proj["paineis"])):
        x0, y0, x1, y1 = rect
        arq = pasta / f"quadro_{i + 1}.png"
        if arq.exists():
            img = ImageOps.fit(Image.open(arq).convert("RGB"), (x1 - x0, y1 - y0),
                               method=Image.LANCZOS, centering=(0.5, 0.35))
            pagina.paste(img, (x0, y0))
        else:
            d.rectangle(rect, fill=(235, 235, 235))
            d.text(((x0 + x1) / 2, (y0 + y1) / 2), f"quadro {i + 1}", fill=(150, 150, 150),
                   font=fonte(40), anchor="mm")
        textos = [t.strip() for t in re.split(r"\n\s*\n", p.get("balao", "")) if t.strip()]
        xys = p.get("baloes_xy") or []
        escala = {"pequeno": 0.8, "grande": 1.25}.get(p.get("tam_balao"), 1.0)
        for k, (texto, pos) in enumerate(zip(textos, posicoes_baloes(p.get("pos_balao", "automática"),
                                                                    len(textos), proj["rtl"]))):
            xy = xys[k] if k < len(xys) and xys[k] else None
            meus = [c["caixa"] for c in caixas if c["quadro"] == i]
            cx = desenhar_balao(pagina, rect, texto, p.get("tipo_balao", "fala"), pos, xy, escala, meus)
            if cx:
                caixas.append({"quadro": i, "balao": k, "caixa": cx})
        d.rectangle(rect, outline=(0, 0, 0), width=6)
    # geometria para a tela: clicar num quadro e arrastar baloes
    proj["geometria"] = {"w": PAG_W, "h": PAG_H, "quadros": [list(r) for r in rects], "baloes": caixas}
    gravar_png(pagina, pasta / "pagina.png")
    proj["versao"] = proj.get("versao", 0) + 1


# ---------------------------------------------------------------- projetos
projetos = {}


def salvar(proj):
    (SAIDA / proj["id"] / "projeto.json").write_text(json.dumps(proj, ensure_ascii=False, indent=1),
                                                     encoding="utf-8")


def obter(pid):
    if pid not in projetos:
        arq = SAIDA / pid / "projeto.json"
        if not re.fullmatch(r"[\w-]+", pid) or not arq.exists():
            return None
        projetos[pid] = json.loads(arq.read_text(encoding="utf-8"))
    return projetos[pid]


def gerar_quadros(proj, indices):
    fichas = carregar_fichas()
    pasta = SAIDA / proj["id"]
    rects = retangulos(proj["layout"], proj["rtl"])
    proj["status"] = "gerando"
    try:
        if estado_motor["estado"] != "pronto":
            proj["mensagem"] = "Ligando o motor (ComfyUI)…"
            ligar_comfy()
            if estado_motor["estado"] != "pronto":
                raise RuntimeError(estado_motor["erro"])
        # 1) adapta todas as descricoes antes (CPU), 2) depois gera na GPU
        usar_llm = bool(proj["config"].get("llm", True))
        if usar_llm and estado_llm["estado"] == "ligando":
            proj["mensagem"] = "Esperando a IA de texto ligar…"
            for _ in range(60):
                if estado_llm["estado"] != "ligando":
                    break
                time.sleep(1)
        descricoes = [p.get("descricao", "") for p in proj["paineis"]]
        for i in indices:
            p = proj["paineis"][i]
            proj["mensagem"] = f"Adaptando a descrição do quadro {i + 1}…"
            contexto = [d for j, d in enumerate(descricoes) if j != i]
            p["prompt"] = montar_prompt(p, fichas, usar_llm, contexto)
        with LOCK_GPU:
            for i in indices:
                p = proj["paineis"][i]
                x0, y0, x1, y1 = rects[i]
                w, h = bucket(x1 - x0, y1 - y0)
                p["estado"] = "gerando"
                proj["mensagem"] = f"Gerando quadro {i + 1}…"
                img, seg, pico = gerar_imagem(p["prompt"], w, h, p["seed"], proj["config"])
                gravar_png(img, pasta / f"quadro_{i + 1}.png")
                p.update(estado="pronto", segundos=round(seg, 1), vram_gb=round(pico, 1), tamanho=f"{w}x{h}")
                montar_pagina(proj)
                salvar(proj)
        proj["status"] = "pronto"
        proj["mensagem"] = "Página pronta."
    except Exception as e:  # noqa: BLE001
        proj["status"] = "erro"
        proj["mensagem"] = f"Erro: {e}"
        for p in proj["paineis"]:
            if p.get("estado") == "gerando":
                p["estado"] = "erro"
    salvar(proj)


def novo_projeto(dados):
    pid = time.strftime("%Y%m%d-%H%M%S")
    seed = dados.get("seed")
    seed = int(seed) if str(seed or "").strip().lstrip("-").isdigit() else random.randint(0, 2**31)
    layout = dados.get("layout", "4")
    n = len(retangulos(layout, True))
    paineis = (dados.get("paineis") or [])[:n]
    paineis += [{} for _ in range(n - len(paineis))]
    for i, p in enumerate(paineis):
        p["seed"] = seed + i
        p["estado"] = "fila"
    proj = {"id": pid, "layout": layout, "rtl": bool(dados.get("rtl", True)), "seed": seed,
            "config": dados.get("config", {}), "paineis": paineis, "status": "fila", "mensagem": "Na fila…"}
    (SAIDA / pid).mkdir(parents=True, exist_ok=True)
    projetos[pid] = proj
    montar_pagina(proj)
    salvar(proj)
    threading.Thread(target=gerar_quadros, args=(proj, list(range(n))), daemon=True).start()
    return proj


# ---------------------------------------------------------------- capitulo / PDF
CAPITULOS = RAIZ / "output" / "capitulos"
CAPITULO_JSON = RAIZ / "output" / "capitulo.json"


def listar_paginas():
    """Todas as paginas ja geradas, da mais nova para a mais velha."""
    itens = []
    for pasta in sorted(SAIDA.iterdir(), reverse=True):
        arq = pasta / "projeto.json"
        if not arq.exists() or not (pasta / "pagina.png").exists():
            continue
        try:
            d = json.loads(arq.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        primeira = next((p.get("balao") or p.get("descricao") or "" for p in d.get("paineis", [])
                         if p.get("balao") or p.get("descricao")), "")
        itens.append({"id": d["id"], "layout": d.get("layout"), "status": d.get("status"),
                      "quadros": len(d.get("paineis", [])), "resumo": primeira[:60]})
    return itens


def miniatura(pid):
    pasta = SAIDA / pid
    pag, mini = pasta / "pagina.png", pasta / "mini.jpg"
    if pag.exists() and (not mini.exists() or mini.stat().st_mtime < pag.stat().st_mtime):
        im = Image.open(pag).convert("RGB")
        im.thumbnail((320, 460))
        buf = BytesIO()
        im.save(buf, format="JPEG", quality=82)
        mini.write_bytes(buf.getvalue())
    return mini


def ler_capitulo():
    if CAPITULO_JSON.exists():
        try:
            return json.loads(CAPITULO_JSON.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    return {"titulo": "", "capa": True, "paginas": []}


def capa(titulo, subtitulo=""):
    im = Image.new("RGB", (PAG_W, PAG_H), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([MARG, MARG, PAG_W - MARG, PAG_H - MARG], outline=(0, 0, 0), width=10)
    f = fonte(110)
    corpo = quebrar(titulo, f, PAG_W - 4 * MARG, d)
    d.multiline_text((PAG_W / 2, PAG_H * 0.42), corpo, font=f, fill=(0, 0, 0), anchor="mm",
                     align="center", spacing=20)
    if subtitulo:
        d.text((PAG_W / 2, PAG_H * 0.58), subtitulo, font=fonte(48), fill=(80, 80, 80), anchor="mm")
    return im


def exportar_pdf(titulo, paginas, com_capa=True):
    CAPITULOS.mkdir(parents=True, exist_ok=True)
    imagens = []
    for pid in paginas:
        arq = SAIDA / pid / "pagina.png"
        if re.fullmatch(r"[\w-]+", pid) and arq.exists():
            imagens.append(Image.open(arq).convert("RGB"))
    if not imagens:
        raise ValueError("nenhuma página escolhida")
    if com_capa and titulo.strip():
        imagens.insert(0, capa(titulo.strip(), f"{len(imagens)} páginas"))
    import unicodedata
    ascii_ = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode()
    nome = re.sub(r"[^A-Za-z0-9-]+", "_", ascii_).strip("_") or "capitulo"
    nome = f"{nome}_{time.strftime('%Y%m%d-%H%M%S')}.pdf"
    buf = BytesIO()
    imagens[0].save(buf, format="PDF", save_all=True, append_images=imagens[1:], resolution=200.0,
                    title=titulo or "Mangá")
    (CAPITULOS / nome).write_bytes(buf.getvalue())
    return nome, len(imagens)


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def responder(self, obj, codigo=200):
        corpo = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def arquivo(self, caminho, tipo):
        if not caminho.exists():
            return self.responder({"erro": "não encontrado"}, 404)
        dados = caminho.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def corpo(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def do_GET(self):
        url = urllib.parse.urlparse(self.path).path
        if url in ("/", "/index.html"):
            return self.arquivo(APP / "index.html", "text/html; charset=utf-8")
        if url == "/api/opcoes":
            return self.responder({
                "personagens": carregar_fichas(), "enquadramentos": list(ENQUADRAMENTOS),
                "emocoes": list(EMOCOES), "efeitos": list(EFEITOS), "tipos_balao": TIPOS_BALAO,
                "posicoes": POSICOES, "layouts": LAYOUTS})
        if url == "/api/motor":
            return self.responder({**estado_motor, "llm": estado_llm["estado"], "llm_onde": estado_llm.get("onde", ""),
                                   "vram_gb": round(vram_gb(), 1) if estado_motor["estado"] == "pronto" else None})
        if url == "/api/projetos":
            ids = sorted((p.name for p in SAIDA.iterdir() if (p / "projeto.json").exists()), reverse=True)[:30]
            return self.responder(ids)
        m = re.fullmatch(r"/api/projeto/([\w-]+)", url)
        if m:
            proj = obter(m.group(1))
            return self.responder(proj) if proj else self.responder({"erro": "não existe"}, 404)
        if url == "/api/paginas":
            return self.responder(listar_paginas())
        if url == "/api/capitulo":
            return self.responder(ler_capitulo())
        m = re.fullmatch(r"/arquivos/([\w-]+)/mini\.jpg", url)
        if m:
            return self.arquivo(miniatura(m.group(1)), "image/jpeg")
        m = re.fullmatch(r"/capitulos/([\w.-]+\.pdf)", url)
        if m:
            return self.arquivo(CAPITULOS / m.group(1), "application/pdf")
        m = re.fullmatch(r"/arquivos/([\w-]+)/([\w.-]+\.png)", url)
        if m:
            return self.arquivo(SAIDA / m.group(1) / m.group(2), "image/png")
        self.responder({"erro": "rota desconhecida"}, 404)

    def do_POST(self):
        url = urllib.parse.urlparse(self.path).path
        dados = self.corpo()
        if url == "/api/gerar":
            return self.responder(novo_projeto(dados))
        if url in ("/api/refazer", "/api/baloes"):
            proj = obter(dados.get("id", ""))
            if not proj:
                return self.responder({"erro": "projeto não existe"}, 404)
            if proj["status"] == "gerando":
                return self.responder({"erro": "espere terminar a geração atual"}, 409)
            # atualiza os campos de texto vindos da tela, sem mexer em seed/estado
            for p, novo in zip(proj["paineis"], dados.get("paineis", [])):
                for k in ("descricao", "personagens", "enquadramento", "emocao", "efeito",
                          "balao", "tipo_balao", "pos_balao", "baloes_xy", "tam_balao"):
                    if k in novo:
                        p[k] = novo[k]
            if url == "/api/baloes":
                montar_pagina(proj)
                salvar(proj)
                return self.responder(proj)
            i = int(dados["indice"])
            if "llm" in dados:
                proj["config"]["llm"] = bool(dados["llm"])
            if not dados.get("mesma_seed"):  # "mesma seed" mantem a composicao e muda so o que foi editado
                proj["paineis"][i]["seed"] = random.randint(0, 2**31)
            proj["paineis"][i]["estado"] = "fila"
            proj["status"] = "gerando"
            threading.Thread(target=gerar_quadros, args=(proj, [i]), daemon=True).start()
            return self.responder(proj)
        if url == "/api/capitulo":
            cap = {"titulo": str(dados.get("titulo", ""))[:120], "capa": bool(dados.get("capa", True)),
                   "paginas": [p for p in dados.get("paginas", []) if re.fullmatch(r"[\w-]+", str(p))]}
            CAPITULO_JSON.write_text(json.dumps(cap, ensure_ascii=False, indent=1), encoding="utf-8")
            return self.responder(cap)
        if url == "/api/exportar":
            try:
                nome, n = exportar_pdf(str(dados.get("titulo", "")), dados.get("paginas", []),
                                       bool(dados.get("capa", True)))
            except ValueError as e:
                return self.responder({"erro": str(e)}, 400)
            return self.responder({"arquivo": f"/capitulos/{nome}", "nome": nome, "paginas": n})
        if url == "/api/adaptar":
            painel = dados.get("painel") or {"descricao": dados.get("texto", "")}
            tags, origem = descricao_para_tags(painel, bool(dados.get("llm", True)), dados.get("contexto") or ())
            return self.responder({"tags": tags, "origem": origem})
        if url == "/api/personagem":
            nome = re.sub(r"[^\w -]", "", dados.get("nome", "")).strip()
            tags = dados.get("tags", "").strip()
            if not nome:
                return self.responder({"erro": "nome vazio"}, 400)
            todos = json.loads(FICHAS.read_text(encoding="utf-8"))
            if tags:
                todos[nome] = tags
            else:
                todos.pop(nome, None)
            FICHAS.write_text(json.dumps(todos, ensure_ascii=False, indent=2), encoding="utf-8")
            return self.responder(carregar_fichas())
        if url == "/api/motor":
            if dados.get("acao") == "desligar":
                if LOCK_GPU.locked():
                    return self.responder({"erro": "há uma geração em andamento"}, 409)
                desligar_comfy()
            else:
                threading.Thread(target=ligar_comfy, daemon=True).start()
            return self.responder(estado_motor)
        self.responder({"erro": "rota desconhecida"}, 404)


def main():
    SAIDA.mkdir(parents=True, exist_ok=True)
    servidor = ThreadingHTTPServer(("127.0.0.1", PORTA), Handler)
    threading.Thread(target=ligar_comfy, daemon=True).start()
    threading.Thread(target=ligar_llm, daemon=True).start()
    if TRADUTOR_DIR.exists():  # carrega o tradutor na CPU em segundo plano (~10 s)
        threading.Thread(target=lambda: traduzir(["olá"]), daemon=True).start()
    print(f"Gerador de mangá em http://127.0.0.1:{PORTA}  (feche esta janela ou Ctrl+C para sair)")
    if "--sem-navegador" not in sys.argv:
        webbrowser.open(f"http://127.0.0.1:{PORTA}")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        print("Desligando o ComfyUI e a IA de texto…")
        desligar_comfy()
        desligar_llm()


if __name__ == "__main__":
    main()
