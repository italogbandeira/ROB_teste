"""Gera um processo fictício GRANDE (como os do SEI de verdade) e mede o tempo do agente.

Junta o caso fictício de 7 páginas com ~20 documentos que não interessam ao ressarcimento
(despachos, pesquisas de preço, termos), metade escaneados. Tudo inventado.

Uso (na pasta servico, com o venv ativo):
    python ../ficticios/processo_grande.py            # com o Ollama
    python ../ficticios/processo_grande.py --sem-modelo
"""
from __future__ import annotations

import argparse
import io
import random
import sys
import time
from pathlib import Path

import pymupdf
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "servico"))
sys.path.insert(0, str(RAIZ / "ficticios"))

import gerar  # noqa: E402

TITULOS = [
    "DESPACHO", "DESPACHO DE ENCAMINHAMENTO", "TERMO DE REFERÊNCIA", "PESQUISA DE PREÇOS - SITE",
    "MAPA DE PREÇOS", "DECLARAÇÃO DE DOTAÇÃO ORÇAMENTÁRIA", "ESTUDO TÉCNICO PRELIMINAR",
    "CERTIDÃO", "E-MAIL", "ANEXO - CHECKLIST",
]
TEXTO = ("Encaminhem-se os autos à unidade competente para ciência e providências cabíveis, "
         "observados os prazos regimentais e a legislação aplicável ao caso em análise. ")


def enchimento(caso: gerar.Caso, n: int, rng: random.Random) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for i in range(n):
        c.setFont("Helvetica", 7)
        c.drawString(2 * cm, 1.2 * cm, f"Processo nº {caso.numero_sei}  SEI  DOCUMENTO FICTÍCIO PARA TESTES")
        c.setFont("Helvetica-Bold", 12)
        c.drawString(2 * cm, A4[1] - 2.5 * cm, f"{rng.choice(TITULOS)} Nº {rng.randint(1, 999)}/2025")
        c.setFont("Helvetica", 11)
        y = A4[1] - 4 * cm
        for _ in range(rng.randint(8, 30)):
            c.drawString(2 * cm, y, TEXTO[: rng.randint(60, 95)])
            y -= 0.6 * cm
        c.showPage()
    c.save()
    return buf.getvalue()


def montar(n_extras: int = 20, semente: int = 11) -> tuple[bytes, gerar.Caso]:
    rng = random.Random(semente)
    caso = gerar.caso_ficticio()
    buf = io.BytesIO()
    gerar.desenhar(caso, buf)
    principal = pymupdf.open(stream=gerar.escanear(buf.getvalue()), filetype="pdf")
    extras_txt = pymupdf.open(stream=enchimento(caso, n_extras // 2, rng), filetype="pdf")
    extras_img = pymupdf.open(stream=gerar.escanear(enchimento(caso, n_extras - n_extras // 2, rng)), filetype="pdf")
    saida = pymupdf.open()
    # intercala como num processo real: documentos do caso no meio de despachos
    saida.insert_pdf(extras_txt, from_page=0, to_page=4)
    saida.insert_pdf(principal, from_page=0, to_page=3)
    saida.insert_pdf(extras_img)
    saida.insert_pdf(principal, from_page=4)
    saida.insert_pdf(extras_txt, from_page=5)
    return saida.tobytes(), caso


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sem-modelo", action="store_true")
    ap.add_argument("--extras", type=int, default=20)
    args = ap.parse_args()

    from app import classificador, pdf
    from app.extrator import extrair
    from app.llm import Ollama

    conteudo, caso = montar(args.extras)
    (RAIZ / "ficticios" / "saida").mkdir(exist_ok=True)
    (RAIZ / "ficticios" / "saida" / "processo_grande.pdf").write_bytes(conteudo)

    modelo = None if args.sem_modelo else Ollama()
    t0 = time.perf_counter()
    paginas = pdf.ler_paginas(conteudo)
    t1 = time.perf_counter()
    docs = classificador.separar(paginas, pdf.sumario(conteudo))
    chamadas = []
    if modelo:
        original = modelo.extrair
        def contar(instrucao, texto, esquema):
            chamadas.append(instrucao[:25])
            return original(instrucao, texto, esquema)
        modelo.extrair = contar
    r = extrair(docs, modelo)
    t2 = time.perf_counter()

    print(f"Páginas: {len(paginas)} ({sum(p.ocr for p in paginas)} com OCR)")
    print(f"Documentos: {[d.tipo for d in docs]}")
    print(f"Leitura/OCR: {t1 - t0:.0f} s | Extração (modelo): {t2 - t1:.0f} s | Total: {t2 - t0:.0f} s")
    print(f"Chamadas ao modelo: {len(chamadas)}")
    t = r.triagem
    print(f"CPF {t.cpf_autor.valor} | Nome {t.nome_autor.valor} | CNJ {t.numero_processo_judicial.valor} | "
          f"Produtos {len(r.farmaceutico.produtos)} | Soma {r.valores.soma_valor_despendido.valor}")


if __name__ == "__main__":
    main()
