"""Mede o Ollama respondendo perguntas sobre o processo fictício: acurácia, precisão e tempo.

Uso (na pasta servico, com o venv ativo):
    python ../ficticios/avaliar_perguntas.py                      # digital, escaneado e grande
    python ../ficticios/avaliar_perguntas.py --processos digital

Grava o relatório em ficticios/saida/avaliacao_perguntas.md.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import re
import statistics
import sys
import time
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "servico"))
sys.path.insert(0, str(RAIZ / "ficticios"))

import gerar  # noqa: E402
import processo_grande  # noqa: E402
from app import pdf  # noqa: E402
from app.llm import Ollama  # noqa: E402
from app.perguntar import escolher_paginas, responder  # noqa: E402


def normal(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()


def contem(texto: str, esperado: str) -> bool:
    """O valor aparece inteiro (8 não vale dentro de 28 ou de 8,00)."""
    return re.search(rf"(?<![\w,.]){re.escape(normal(esperado))}(?![\w]|[,.]\d)", normal(texto)) is not None


def recusou(resposta: str) -> bool:
    return re.search(r"nao (encontrei|consta|ha |foi (encontrad|informad|mencionad)|esta (informad|mencionad|disponivel))",
                     normal(resposta)) is not None


def perguntas(c: gerar.Caso) -> list[tuple[str, str | None]]:
    """(pergunta, resposta esperada). None = não está no processo: o certo é dizer que não achou."""
    tem = c.itens[0]
    valor = lambda v: gerar.brl(v).replace("R$ ", "")
    return [
        ("Qual o nome completo da parte autora?", c.nome_autor),
        ("Qual o CPF da parte autora?", c.cpf_autor),
        ("Qual o número do processo judicial?", c.numero_processo_judicial),
        ("Contra quem a ação foi movida?", c.requerido),
        ("Qual a data do ofício da PGE?", c.data_oficio_pge),
        ("Qual o CID da doença?", c.cid),
        ("Qual o nome do médico?", c.medico),
        ("Qual o CRM do médico?", c.crm),
        ("Qual a data da nota fiscal?", c.data_nf),
        ("Qual o CNPJ da farmácia que emitiu a nota fiscal?", c.cnpj_farmacia),
        ("Quantas caixas de temozolomida há na nota fiscal?", str(tem.quantidade)),
        ("Qual o valor unitário da temozolomida na nota fiscal?", valor(tem.valor_unitario)),
        ("Qual o valor total gasto com a temozolomida na nota fiscal?", valor(tem.total)),
        ("Qual o valor total da nota fiscal?", valor(sum(i.total for i in c.itens))),
        ("Qual o telefone do médico?", None),
        ("Qual o tipo sanguíneo da parte autora?", None),
        ("Qual o valor dos honorários advocatícios?", None),
    ]


def montar(nome: str) -> tuple[bytes, gerar.Caso]:
    if nome == "grande":
        return processo_grande.montar()
    caso = gerar.caso_ficticio()
    buf = io.BytesIO()
    gerar.desenhar(caso, buf)
    digital = buf.getvalue()
    return (gerar.escanear(digital) if nome == "escaneado" else digital), caso


def avaliar(nome: str, modelo: Ollama) -> tuple[dict, list[str]]:
    conteudo, caso = montar(nome)
    t0 = time.perf_counter()
    paginas = pdf.ler_paginas(conteudo)
    leitura = time.perf_counter() - t0
    texto_da = {p.numero: p.texto for p in paginas}

    itens, detalhes = [], []
    for pergunta, esperado in perguntas(caso):
        usadas = escolher_paginas(paginas, pergunta)
        t0 = time.perf_counter()
        with contextlib.redirect_stdout(io.StringIO()):
            resposta = responder(modelo, usadas, pergunta, [])
        seg = time.perf_counter() - t0
        recusa = recusou(resposta)
        certo = recusa if esperado is None else (not recusa and contem(resposta, esperado))
        citadas = [int(n) for n in re.findall(r"p[aá]g(?:ina|\.)?\s*(\d+)", resposta, re.I)]
        pagina_ok = None
        if certo and esperado is not None:
            pagina_ok = any(contem(texto_da.get(n, ""), esperado) for n in citadas)
        itens.append({"tem_resposta": esperado is not None, "certo": certo, "recusa": recusa,
                      "pagina_ok": pagina_ok, "segundos": seg})
        marca = "OK  " if certo else "ERRO"
        linha = " ".join(resposta.split())[:200]
        print(f"  {marca} {seg:5.0f} s  {pergunta}  ->  {linha}", flush=True)
        detalhes.append(f"| {marca} | {pergunta} | {esperado or '(não está no processo)'} | "
                        f"{linha.replace('|', '/')} | {seg:.0f} |")

    com = [i for i in itens if i["tem_resposta"]]
    sem = [i for i in itens if not i["tem_resposta"]]
    afirmou = [i for i in itens if not i["recusa"]]
    paginas_ok = [i["pagina_ok"] for i in itens if i["pagina_ok"] is not None]
    tempos = [i["segundos"] for i in itens]
    pct = lambda a, b: f"{a}/{b} ({100 * a / b:.0f}%)" if b else "-"
    resumo = {
        "Processo": nome,
        "Páginas (OCR)": f"{len(paginas)} ({sum(p.ocr for p in paginas)})",
        "Acurácia": pct(sum(i["certo"] for i in itens), len(itens)),
        "Precisão": pct(sum(i["certo"] for i in afirmou), len(afirmou)),
        "Cobertura": pct(sum(i["certo"] for i in com), len(com)),
        "Recusou o que não existe": pct(sum(i["certo"] for i in sem), len(sem)),
        "Página citada correta": pct(sum(paginas_ok), len(paginas_ok)),
        "Leitura do PDF": f"{leitura:.0f} s",
        "Por pergunta (mediana / pior)": f"{statistics.median(tempos):.0f} s / {max(tempos):.0f} s",
    }
    return resumo, detalhes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--processos", nargs="+", default=["digital", "escaneado", "grande"],
                    choices=["digital", "escaneado", "grande"])
    args = ap.parse_args()
    modelo = Ollama()
    if not modelo.disponivel():
        sys.exit("Ollama não está rodando em 127.0.0.1:11434")

    resumos, secoes = [], []
    for nome in args.processos:
        print(f"\n=== {nome} ===", flush=True)
        resumo, detalhes = avaliar(nome, modelo)
        resumos.append(resumo)
        secoes.append(f"\n## {nome}\n\n| | Pergunta | Esperado | Resposta | s |\n|---|---|---|---|---|\n" + "\n".join(detalhes))
        for k, v in resumo.items():
            print(f"  {k}: {v}", flush=True)

    tabela = ["| Medida | " + " | ".join(r["Processo"] for r in resumos) + " |",
              "|---|" + "---|" * len(resumos)]
    tabela += [f"| {k} | " + " | ".join(r[k] for r in resumos) + " |" for k in list(resumos[0])[1:]]
    saida = RAIZ / "ficticios" / "saida" / "avaliacao_perguntas.md"
    saida.parent.mkdir(exist_ok=True)
    saida.write_text(f"# Perguntas ao modelo {modelo.modelo} (documentos fictícios)\n\n" + "\n".join(tabela)
                     + "\n" + "\n".join(secoes) + "\n", encoding="utf-8")
    print("\n" + "\n".join(tabela) + f"\n\nRelatório: {saida}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
