"""Robô: percorre a lista de processos do SEI, gera o PDF de cada um pela extensão, espera o agente
ler e conclui (planilha na Área de Trabalho + ficha de aprendizado). Passa de página quando acaba.

Uso (na raiz do repositório, com o agente ligado):
    servico\\.venv\\Scripts\\python ferramentas\\robo_sei.py [--max 20] [--janela 19:00-06:00]

- Abre um Chrome SÓ DO ROBÔ (perfil em ~/.agente-sei-sici/robo-perfil). Na primeira vez faça o login
  no SEI nessa janela; a sessão fica guardada no perfil. A senha nunca passa por aqui.
- Pula quem já foi feito (caderno em ~/.agente-sei-sici/robo.db, só com impressão digital do número).
- Para com segurança: crie o arquivo ~/.agente-sei-sici/parar.txt ou aperte Ctrl+C.
- Só LÊ o SEI: não assina, não envia, não tramita.
- Nenhum número de processo vai para tela, log ou relatório: só a posição (página 2, nº 3).
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import re
import random
import secrets
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, time as hora
from pathlib import Path

from playwright.sync_api import Error as ErroPlaywright
from playwright.sync_api import TimeoutError as TempoEsgotado
from playwright.sync_api import sync_playwright

RAIZ = Path(__file__).resolve().parents[1]
EXT = RAIZ / "extensao"
BASE = Path.home() / ".agente-sei-sici"
SEI_PADRAO = "https://sei.pe.gov.br/sei"
AGENTE_URL = ["http://127.0.0.1:8765"]  # troca com --agente (testes usam outra porta)
CABECALHO = {"Origin": "chrome-extension://robo"}

RE_NUMERO = re.compile(r"\d[\d.]*/\d{4}-\d{2}")
LINKS = ('a.processoVisualizado, a.processoNaoVisualizado, '
         '#tblProcessosRecebidos a[href*="procedimento_trabalhar"], #tblProcessosGerados a[href*="procedimento_trabalhar"], '
         '#tblProcessosDetalhado a[href*="procedimento_trabalhar"]')
PROXIMA = ('#lnkInfraProximaPaginaSuperior, #lnkInfraProximaPaginaInferior, a[id*="ProximaPagina"], '
           'a:has-text("Próxima"), a[title*="Próxima" i]')
SENHA = 'input[type="password"], #pwdSenha'


# ---------- agente ----------

def token_do_agente() -> str:
    """O mesmo token que o agente exige: AGENTE_TOKEN ou o arquivo token.txt da pasta de dados."""
    import os
    if valor := os.environ.get("AGENTE_TOKEN"):
        return valor
    arquivo = BASE / "token.txt"
    return arquivo.read_text(encoding="utf-8").strip() if arquivo.exists() else ""


def agente(caminho: str, metodo: str = "GET"):
    req = urllib.request.Request(AGENTE_URL[0] + caminho, headers={**CABECALHO, "X-Agente-Token": token_do_agente()},
                                 method=metodo)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


# ---------- caderno (quem já foi feito) ----------

class Caderno:
    """Guarda só uma impressão digital (com sal local) de cada número, nunca o número."""

    def __init__(self, arquivo: Path):
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(arquivo)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS feitos (h TEXT PRIMARY KEY, status TEXT NOT NULL,
                tentativas INTEGER NOT NULL DEFAULT 0, segundos REAL, quando TEXT NOT NULL);""")
        sal = self.db.execute("SELECT v FROM meta WHERE k = 'sal'").fetchone()
        if not sal:
            self.db.execute("INSERT INTO meta VALUES ('sal', ?)", (secrets.token_hex(16),))
            self.db.commit()
            sal = self.db.execute("SELECT v FROM meta WHERE k = 'sal'").fetchone()
        self.sal = sal[0]

    def _h(self, numero: str) -> str:
        return hashlib.sha256((self.sal + numero).encode()).hexdigest()

    def feito(self, numero: str, max_tentativas: int) -> bool:
        linha = self.db.execute("SELECT status, tentativas FROM feitos WHERE h = ?", (self._h(numero),)).fetchone()
        return bool(linha) and (linha[0] == "ok" or linha[1] >= max_tentativas)

    def marcar(self, numero: str, status: str, segundos: float | None = None) -> None:
        self.db.execute(
            "INSERT INTO feitos (h, status, tentativas, segundos, quando) VALUES (?, ?, 1, ?, ?) "
            "ON CONFLICT(h) DO UPDATE SET status = ?, tentativas = tentativas + 1, segundos = ?, quando = ?",
            (self._h(numero), status, segundos, datetime.now().isoformat(timespec="seconds"),
             status, segundos, datetime.now().isoformat(timespec="seconds")))
        self.db.commit()


# ---------- apoio ----------

def sem_dormir() -> None:
    """Pede ao Windows para não suspender enquanto o robô roda (vale só para este processo)."""
    if sys.platform == "win32":
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)  # CONTINUOUS | SYSTEM_REQUIRED


def dentro_da_janela(janela: str | None) -> bool:
    if not janela:
        return True
    ini, fim = (hora(*map(int, p.split(":"))) for p in janela.split("-"))
    agora = datetime.now().time()
    return ini <= agora <= fim if ini <= fim else agora >= ini or agora <= fim


def parar_pedido() -> bool:
    return (BASE / "parar.txt").exists()


def esperar_login(pg, limite_min: int = 30) -> bool:
    """Se aparecer a tela de login, espera a pessoa entrar (a janela do robô é visível)."""
    if not pg.locator(SENHA).count():
        return True
    print("⚠ O SEI pediu login. Entre na janela do robô; eu continuo sozinho depois.")
    fim = time.time() + limite_min * 60
    while time.time() < fim:
        if parar_pedido():
            return False
        if not pg.locator(SENHA).count() and pg.locator(LINKS).count():
            return True
        time.sleep(3)
    return False


def listar(pg) -> list[tuple[str, str]]:
    achados = []
    for a in pg.locator(LINKS).all():
        texto = (a.inner_text() or "").strip()
        href = a.get_attribute("href")
        if href and RE_NUMERO.fullmatch(texto):
            achados.append((texto, pg.evaluate("(h) => new URL(h, location.href).href", href)))
    return list(dict.fromkeys(achados))  # sem repetidos, na ordem da tela


def tratar(ctx, href: str, tempo_max_min: int, ver) -> tuple[str, float]:
    """Um processo, do clique no SEI até a planilha. Devolve ("ok"|"erro:<motivo>", segundos)."""
    inicio = time.time()
    antes = {p["id"] for p in agente("/processos")}
    pg = ctx.new_page()
    try:
        pg.goto(href, wait_until="domcontentloaded", timeout=90000)
        try:
            pg.wait_for_selector("#agente-barra button", timeout=60000)
        except TempoEsgotado:
            return ("erro:sessão expirada" if pg.locator(SENHA).count() else "erro:barra da extensão não apareceu"), time.time() - inicio
        pg.wait_for_load_state("load", timeout=90000)
        msg = "#agente-barra .agente-msg"
        tipo, texto = "erro", ""
        for _tentativa in range(6):  # o ícone de PDF fica num quadro que carrega depois da barra
            pg.wait_for_timeout(4000)
            pg.evaluate("() => { const m = document.querySelector('#agente-barra .agente-msg'); if (m) delete m.dataset.tipo; }")
            pg.click("#agente-barra button")
            pg.wait_for_function("['ok','erro'].includes(document.querySelector('#agente-barra .agente-msg')?.dataset.tipo)",
                                 timeout=90000)
            tipo, texto = pg.locator(msg).get_attribute("data-tipo"), pg.locator(msg).inner_text()
            if tipo == "ok" or not re.search(r"Não achei o ícone|não abriu", texto):
                break
        if tipo != "ok":
            return f"erro:extensão: {texto[:90]}", time.time() - inicio
        limite = time.time() + tempo_max_min * 60
        novo = None
        while time.time() < limite and not novo:  # o SEI gera o PDF e o download entra na fila
            novo = next((p for p in agente("/processos") if p["id"] not in antes), None)
            time.sleep(3)
        if not novo:
            return "erro:o PDF não chegou ao agente", time.time() - inicio
        while time.time() < limite:
            item = agente(f"/processos/{novo['id']}")
            if item["situacao"] == "erro":
                return "erro:agente não conseguiu ler", time.time() - inicio
            if item["situacao"] == "pronto":
                agente(f"/processos/{novo['id']}/concluir", "POST")
                return "ok", time.time() - inicio
            ver(item)
            time.sleep(5)
        return "erro:tempo esgotado na leitura", time.time() - inicio
    except (TempoEsgotado, ErroPlaywright, OSError) as e:
        return f"erro:{type(e).__name__}", time.time() - inicio
    finally:
        pg.close()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sei", default=SEI_PADRAO, help="endereço do SEI ou da página de controle de processos")
    ap.add_argument("--max", type=int, default=0, help="para depois de N processos novos (0 = sem limite)")
    ap.add_argument("--pausa", type=int, default=45, help="pausa média, em segundos, entre processos (varia de 60% a 160%)")
    ap.add_argument("--janela", help="só roda neste horário, ex.: 19:00-06:00")
    ap.add_argument("--tentativas", type=int, default=2, help="tentativas por processo com erro")
    ap.add_argument("--tempo-max", type=int, default=45, help="minutos máximos por processo")
    ap.add_argument("--diagnostico", action="store_true", help="só confere a tela: conta links e botão de próxima página")
    ap.add_argument("--agente", default=AGENTE_URL[0], help="endereço do agente (padrão: o de uso normal)")
    ap.add_argument("--sem-tela", action="store_true", help="Chrome invisível (só para testes no SEI simulado)")
    ap.add_argument("--perfil", default=str(BASE / "robo-perfil"))
    ap.add_argument("--caderno", default=str(BASE / "robo.db"))
    args = ap.parse_args()

    if not re.fullmatch(r"http://(127\.0\.0\.1|localhost):\d+", args.agente):
        print("O agente precisa estar em 127.0.0.1.")
        return 1
    AGENTE_URL[0] = args.agente
    try:
        saude = agente("/saude")
    except urllib.error.HTTPError as e:
        print("O agente recusou o token." if e.code == 401 else f"O agente respondeu {e.code}.",
              "Confira o arquivo token.txt em ~/.agente-sei-sici.")
        return 1
    except OSError:
        print("O agente não está ligado. Abra o atalho “Ligar agente SEI-SICI” e tente de novo.")
        return 1
    print(f"Agente ligado (modelo {'pronto' if saude['modelo_disponivel'] else 'INDISPONÍVEL'}).")
    BASE.mkdir(parents=True, exist_ok=True)
    (BASE / "parar.txt").unlink(missing_ok=True)
    sem_dormir()
    caderno = Caderno(Path(args.caderno))
    stats = {"ok": 0, "pulados": 0, "erros": 0}
    tempos: list[float] = []
    falhas: list[str] = []

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            args.perfil, channel="chromium", headless=args.sem_tela, accept_downloads=True,
            args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"])
        sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker", timeout=15000)
        sw.evaluate("([url, token]) => chrome.storage.local.set({servico: url, token, capturarDownloadsSei: true, apagarPdfBaixado: true})",
                    [args.agente, token_do_agente()])
        lista = ctx.new_page()
        lista.goto(args.sei, wait_until="domcontentloaded", timeout=90000)
        if not esperar_login(lista):
            print("Sem login. Parando.")
            ctx.close()
            return 1
        lista.wait_for_selector(LINKS, timeout=120000)

        pagina = 0
        primeiro_da_pagina_anterior = None
        try:
            while True:
                pagina += 1
                itens = listar(lista)
                if args.diagnostico:
                    print(f"[diagnóstico] página {pagina}: {len(itens)} processos na tela; "
                          f"botão de próxima página: {'sim' if lista.locator(PROXIMA).count() else 'não'}")
                    break
                if not itens or itens[0] == primeiro_da_pagina_anterior:
                    break
                primeiro_da_pagina_anterior = itens[0]
                for pos, (numero, href) in enumerate(itens, start=1):
                    if parar_pedido():
                        raise KeyboardInterrupt
                    if caderno.feito(numero, args.tentativas):
                        stats["pulados"] += 1
                        continue
                    while not dentro_da_janela(args.janela):
                        print("Fora do horário; esperando…")
                        time.sleep(60)
                        if parar_pedido():
                            raise KeyboardInterrupt
                    status, seg = tratar(ctx, href, args.tempo_max,
                                         lambda item: None)
                    caderno.marcar(numero, "ok" if status == "ok" else "erro", seg)
                    if status == "ok":
                        stats["ok"] += 1
                        tempos.append(seg)
                    else:
                        stats["erros"] += 1
                        falhas.append(f"página {pagina}, nº {pos}: {status[5:]}")
                    print(f"[página {pagina}, nº {pos}] {status} em {seg:.0f}s")
                    if status == "erro:sessão expirada" and not esperar_login(lista):
                        raise KeyboardInterrupt
                    if args.max and stats["ok"] >= args.max:
                        raise KeyboardInterrupt
                    time.sleep(random.uniform(0.6, 1.6) * args.pausa)  # ritmo irregular, sem sobrecarregar o SEI
                proxima = lista.locator(PROXIMA)
                if not proxima.count():
                    break
                proxima.first.click()
                lista.wait_for_load_state("domcontentloaded")
                lista.wait_for_selector(LINKS, timeout=60000)
        except KeyboardInterrupt:
            print("Parando a pedido.")
        finally:
            ctx.close()

    media = f"{sum(tempos) / len(tempos):.0f}s" if tempos else "-"
    relatorio = [f"Relatório {datetime.now():%d/%m/%Y %H:%M}", f"  lidos e concluídos: {stats['ok']} (média {media})",
                 f"  já feitos antes (pulados): {stats['pulados']}", f"  com erro: {stats['erros']}", *("    - " + f for f in falhas)]
    print("\n".join(relatorio))
    (BASE / f"robo-relatorio-{datetime.now():%Y-%m-%d_%H%M}.txt").write_text("\n".join(relatorio), encoding="utf-8")
    return 0 if not stats["erros"] else 2


if __name__ == "__main__":
    sys.exit(main())
