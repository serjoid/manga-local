"""Gera um quadro ou uma pagina de manga no ComfyUI local (porta 8188).

Uso (com o ComfyUI ja aberto por iniciar_comfyui.ps1):
  python gerar.py --modo quadro --personagem aiko --cena "close-up, surprised, looking at viewer, rain"
  python gerar.py --modo pagina --personagem aiko kenji --cena "rooftop, confrontation, wind"

Mede o tempo por imagem e o pico de VRAM da Arc (lido do proprio ComfyUI em
/system_stats) e grava tudo em output/registro.csv.
So usa a biblioteca padrao do Python.
"""
import argparse
import copy
import csv
import json
import random
import threading
import time
import urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
URL = "http://127.0.0.1:8188"

QUALIDADE = "masterpiece, best quality, newest, absurdres, highres"
ESTILO = "monochrome, greyscale, manga, comic, screentone, halftone, ink, lineart"
NEGATIVO = ("nsfw, worst quality, old, early, low quality, lowres, signature, username, "
            "logo, artist name, watermark, bad hands, mutated hands, extra digits, color, "
            "colorful, 3d, realistic, text, english text")
MODOS = {
    # largura, altura, tags extras
    "quadro": (1216, 832, "speech bubble, blank speech bubble"),
    "pagina": (832, 1216, "multiple panels, panel borders, speech bubble, blank speech bubble"),
}


def http(metodo, caminho, corpo=None):
    dados = json.dumps(corpo).encode() if corpo is not None else None
    req = urllib.request.Request(URL + caminho, data=dados, method=metodo,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def vram_usada_gb():
    dev = http("GET", "/system_stats")["devices"][0]
    return (dev["vram_total"] - dev["vram_free"]) / 1024**3, dev["vram_total"] / 1024**3, dev["name"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--modo", choices=MODOS, default="quadro")
    p.add_argument("--personagem", nargs="*", default=[], help="nomes do personagens.json")
    p.add_argument("--cena", default="", help="tags da cena, em ingles")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--passos", type=int, default=28)
    p.add_argument("--cfg", type=float, default=5.5)
    p.add_argument("--lora", type=float, default=0.6, help="forca do heavy-line (0 = desliga)")
    p.add_argument("--quantas", type=int, default=1)
    a = p.parse_args()

    fichas = json.loads((AQUI / "personagens.json").read_text(encoding="utf-8"))
    larg, alt, extra = MODOS[a.modo]
    pessoas = ", ".join(fichas[n] for n in a.personagem)
    positivo = ", ".join(x for x in (QUALIDADE, ESTILO, pessoas, a.cena, extra) if x)

    base = json.loads((AQUI / "fluxos" / "manga_noobai_api.json").read_text(encoding="utf-8"))
    base["6"]["inputs"]["text"] = positivo
    base["7"]["inputs"]["text"] = NEGATIVO
    base["5"]["inputs"].update(width=larg, height=alt)
    base["10"]["inputs"].update(strength_model=a.lora, strength_clip=a.lora)
    base["3"]["inputs"].update(steps=a.passos, cfg=a.cfg)

    antes, total, nome_gpu = vram_usada_gb()
    print(f"GPU: {nome_gpu} | {total:.1f} GB | ja em uso antes: {antes:.1f} GB")
    print("Prompt:", positivo)

    registro = AQUI / "output" / "registro.csv"
    registro.parent.mkdir(exist_ok=True)
    novo = not registro.exists()
    seed = a.seed if a.seed is not None else random.randint(0, 2**31)

    for i in range(a.quantas):
        fluxo = copy.deepcopy(base)
        fluxo["3"]["inputs"]["seed"] = seed + i
        fluxo["9"]["inputs"]["filename_prefix"] = f"manga_{a.modo}"

        pico = [antes]
        parar = threading.Event()

        def amostrar():
            while not parar.is_set():
                try:
                    pico[0] = max(pico[0], vram_usada_gb()[0])
                except Exception:
                    pass
                parar.wait(0.5)

        t = threading.Thread(target=amostrar, daemon=True)
        t.start()
        inicio = time.perf_counter()
        pid = http("POST", "/prompt", {"prompt": fluxo})["prompt_id"]
        while True:
            hist = http("GET", f"/history/{pid}")
            if pid in hist:
                break
            time.sleep(0.5)
        segundos = time.perf_counter() - inicio
        parar.set()
        t.join()

        st = hist[pid].get("status", {})
        if st.get("status_str") == "error":
            print("ERRO:", json.dumps(st.get("messages"), ensure_ascii=False)[:2000])
            return 1
        arqs = [img["filename"] for no in hist[pid]["outputs"].values() for img in no.get("images", [])]
        print(f"[{i+1}/{a.quantas}] seed={seed+i} {segundos:.1f}s | pico VRAM {pico[0]:.1f} GB | {arqs}")

        with registro.open("a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if novo:
                w.writerow(["data", "modo", "seed", "passos", "cfg", "lora", "largura", "altura",
                            "segundos", "pico_vram_gb", "arquivo", "prompt"])
                novo = False
            w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), a.modo, seed + i, a.passos, a.cfg, a.lora,
                        larg, alt, f"{segundos:.1f}", f"{pico[0]:.2f}", ";".join(arqs), positivo])
    print("Obs.: a primeira imagem inclui o carregamento do modelo; as seguintes medem so a geracao.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
