"""Teste ponta a ponta da extensão no SEI simulado, com download de verdade.

Abre o Chromium do Playwright com a extensão carregada, entra no SEI simulado, clica em
"Gerar PDF do processo" (com o envio automático ligado) e confere se o PDF chegou ao serviço local.

Antes, deixe rodando (cada um num terminal):
    cd servico; python -m app
    python -m http.server 8080 --bind 127.0.0.1 --directory ferramentas
E coloque um PDF fictício em ferramentas/sei-simulado/sei/SEI_3503055453.953893_2025-74.pdf
(ex.: copie ficticios/saida/processo_grande.pdf, gerado por ficticios/processo_grande.py).

Uso (na raiz do repositório):
    servico\\.venv\\Scripts\\python ferramentas\\testar_extensao.py [--esperar]
Requer: pip install playwright; python -m playwright install chromium
(O Chrome comum não carrega extensão por linha de comando; o Chromium do Playwright carrega.)
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

RAIZ = Path(__file__).resolve().parents[1]
EXT = RAIZ / "extensao"
SEI = "http://127.0.0.1:8080/sei-simulado/sei/"
SERVICO = "http://127.0.0.1:8765"
CABECALHO = {"Origin": "chrome-extension://teste"}


def get(caminho: str):
    req = urllib.request.Request(SERVICO + caminho, headers=CABECALHO)
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--esperar", action="store_true", help="espera o agente terminar e mostra o resultado")
    args = ap.parse_args()

    antes = {p["id"] for p in get("/processos")}
    with sync_playwright() as p, tempfile.TemporaryDirectory() as perfil:
        ctx = p.chromium.launch_persistent_context(
            perfil, channel="chromium", headless=True,
            args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"],
        )
        sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker", timeout=10000)
        sw.evaluate("chrome.storage.local.set({capturarDownloadsSei: true})")
        pg = ctx.new_page()
        pg.goto(SEI)
        pg.wait_for_selector("#agente-barra button", timeout=10000)
        t0 = time.time()
        pg.click("#agente-barra button")
        pg.wait_for_function(
            "['ok','erro'].includes(document.querySelector('#agente-barra .agente-msg').dataset.tipo)", timeout=30000
        )
        print("Extensão:", pg.inner_text("#agente-barra .agente-msg"))
        pg.wait_for_timeout(2500)
        print("SEI:", pg.frame(name="ifrVisualizacao").inner_text("#status"))
        novo = None
        for _ in range(60):
            novos = [x for x in get("/processos") if x["id"] not in antes]
            if novos:
                novo = novos[0]
                break
            time.sleep(0.5)
        ctx.close()

    if not novo:
        print("FALHOU: o PDF não chegou ao serviço em 30 s.")
        return 1
    print(f"OK: PDF chegou ao serviço {time.time() - t0:.1f} s após o clique (id {novo['id']}).")
    if args.esperar:
        while (r := get(f"/processos/{novo['id']}"))["situacao"] not in ("pronto", "erro"):
            time.sleep(5)
        print(f"Agente terminou em {time.time() - t0:.0f} s: {r['situacao']}")
        if r["resultado"]:
            t = r["resultado"]["triagem"]
            print(f"  Nº SEI {t['numero_sei']['valor']} | CPF {t['cpf_autor']['valor']} | Nome {t['nome_autor']['valor']}")
            for prod in r["resultado"]["farmaceutico"]["produtos"]:
                print(f"  {prod['produto']['valor']} | {prod['quantidade']['valor']} | {prod['valor']['valor']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
