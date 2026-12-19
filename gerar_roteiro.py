"""Gera um capitulo inteiro a partir de um roteiro .json, usando o gerador (app/servidor.py) ja aberto.

Uso:  python gerar_roteiro.py roteiros/02_o_selo_partido.json [--md] [--paginas 1,3]
  --md        so escreve a versao legivel do roteiro (.md) ao lado do .json, sem gerar nada
  --paginas   gera so as paginas indicadas (contando de 1)
No fim, as paginas geradas vao para a aba "Capitulo / PDF" e o PDF e exportado.
"""
import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

URL = "http://127.0.0.1:8189"
NOMES = {"1": "página inteira", "2": "2 quadros", "4": "4 quadros (largo, dois no meio, largo)",
         "4g": "4 em grade", "6": "6 quadros"}


def api(caminho, corpo=None):
    req = urllib.request.Request(URL + caminho, data=None if corpo is None else json.dumps(corpo).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def escrever_md(rot, destino):
    L = [f"# {rot['titulo']}", "", rot.get("resumo", ""), ""]
    if rot.get("personagens_novos"):
        L += ["**Personagens novos** (cadastrados sozinhos pelo `gerar_roteiro.py`):", ""]
        L += [f"- **{n}**: `{t}`" for n, t in rot["personagens_novos"].items()] + [""]
    L += [f"Seed sugerida: {rot.get('seed', 'qualquer')}. Deixe \"Adaptar a descrição com IA\" marcado.", ""]
    for n, pg in enumerate(rot["paginas"], 1):
        L += ["---", "", f"## Página {n} · tipo **{NOMES.get(pg['layout'], pg['layout'])}**", ""]
        if pg.get("nota"):
            L += [f"_{pg['nota']}_", ""]
        for i, p in enumerate(pg["paineis"], 1):
            det = [f"Personagens: {', '.join('**' + x + '**' for x in p['personagens']) or 'nenhum'}",
                   f"Enquadramento: {p.get('enquadramento', 'automático')}"]
            if p.get("emocao", "—") != "—":
                det.append(f"Emoção: {p['emocao']}")
            if p.get("efeito", "—") != "—":
                det.append(f"Efeito: {p['efeito']}")
            L += [f"**Quadro {i}**", f"- {' · '.join(det)}", f"- Descrição: {p['descricao']}"]
            if p.get("balao"):
                tipo = p.get("tipo_balao", "fala")
                pos = f", {p['pos_balao']}" if p.get("pos_balao", "automática") != "automática" else ""
                texto = p["balao"].replace("\n\n", "` / `")
                L.append(f"- Balão (**{tipo}**{pos}): `{texto}`")
            L.append("")
    destino.write_text("\n".join(L), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roteiro")
    ap.add_argument("--md", action="store_true")
    ap.add_argument("--paginas", default="")
    a = ap.parse_args()
    arq = Path(a.roteiro)
    rot = json.loads(arq.read_text(encoding="utf-8"))
    escrever_md(rot, arq.with_suffix(".md"))
    if a.md:
        return

    fichas = api("/api/opcoes")["personagens"]
    for nome, tags in rot.get("personagens_novos", {}).items():
        if nome not in fichas:
            api("/api/personagem", {"nome": nome, "tags": tags})
            print("personagem cadastrado:", nome, flush=True)

    escolha = {int(x) for x in a.paginas.split(",") if x.strip()}
    ids, inicio = [], time.time()
    for n, pg in enumerate(rot["paginas"], 1):
        if escolha and n not in escolha:
            continue
        pj = api("/api/gerar", {"layout": pg["layout"], "rtl": True, "seed": rot.get("seed", ""),
                                "config": {"llm": True, "passos": 28, "cfg": 5.5, "lora": 0.6},
                                "paineis": pg["paineis"]})
        t0 = time.time()
        while pj["status"] in ("fila", "gerando"):
            time.sleep(3)
            pj = api(f"/api/projeto/{pj['id']}")
        tempos = [p.get("segundos") for p in pj["paineis"]]
        print(f"página {n}: {pj['id']} {pj['status']} em {time.time() - t0:.0f}s · quadros {tempos}", flush=True)
        if pj["status"] == "pronto":
            ids.append(pj["id"])

    if ids:
        cap = {"titulo": rot["titulo"], "capa": True, "paginas": ids}
        api("/api/capitulo", cap)
        r = api("/api/exportar", cap)
        print(f"PDF: output{r['arquivo']} ({r['paginas']} páginas) · total {time.time() - inicio:.0f}s", flush=True)
    print("IDS", " ".join(ids), flush=True)


if __name__ == "__main__":
    sys.exit(main())
