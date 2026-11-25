"""Documentos fictícios DIFÍCEIS, para ver onde o agente falha.

Gera variações da nota fiscal do caso fictício:
  - "foto de celular": perspectiva, sombra, baixa resolução
  - "foto deitada": a mesma foto girada 90°
  - "cupom fiscal": recibo estreito de farmácia, fonte de impressora térmica, apagado
e roda o agente em cada uma, comparando com o gabarito.

Uso (na pasta servico):  python ../ficticios/dificeis.py [--sem-modelo]
"""
from __future__ import annotations

import argparse
import io
import random
import sys
import time
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "servico"))
sys.path.insert(0, str(RAIZ / "ficticios"))

import gerar  # noqa: E402

SAIDA = RAIZ / "ficticios" / "saida" / "dificeis"


def pagina_nf(caso: gerar.Caso, dpi: int = 150) -> Image.Image:
    buf = io.BytesIO()
    gerar.desenhar(caso, buf)
    with pymupdf.open(stream=buf.getvalue(), filetype="pdf") as doc:
        pix = doc[-1].get_pixmap(dpi=dpi)  # última página = DANFE
        return Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")


def foto_celular(img: Image.Image, rng: random.Random) -> Image.Image:
    w, h = img.size
    # perspectiva: papel fotografado de um ângulo
    m = 0.06
    destino = [(rng.uniform(0, m) * w, rng.uniform(0, m) * h), (w - rng.uniform(0, m) * w, rng.uniform(0, m / 2) * h),
               (w - rng.uniform(0, m / 2) * w, h - rng.uniform(0, m) * h), (rng.uniform(0, m) * w, h - rng.uniform(0, m / 2) * h)]
    fundo = Image.new("RGB", (int(w * 1.1), int(h * 1.1)), (90, 80, 70))  # mesa
    fundo.paste(img, (int(w * 0.05), int(h * 0.05)))
    coef = _coeficientes([(0, 0), (w, 0), (w, h), (0, h)], destino)
    img = fundo.transform((w, h), Image.PERSPECTIVE, coef, Image.BICUBIC)
    # sombra de um lado e luz amarelada
    sombra = Image.linear_gradient("L").rotate(rng.choice([90, -90])).resize(img.size)
    img = Image.composite(img, ImageEnhance.Brightness(img).enhance(0.55), sombra)
    img = Image.blend(img, Image.new("RGB", img.size, (255, 236, 190)), 0.12)
    img = img.filter(ImageFilter.GaussianBlur(0.8)).resize((int(w * 0.8), int(h * 0.8)))
    return img


def _coeficientes(origem, destino):
    import numpy as np

    linhas = []
    for (x, y), (u, v) in zip(destino, origem):
        linhas.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        linhas.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    a = np.array(linhas, dtype=float)
    b = np.array(origem, dtype=float).reshape(8)
    return np.linalg.solve(a, b).tolist()


def cupom_fiscal(caso: gerar.Caso, rng: random.Random) -> Image.Image:
    try:
        fonte = ImageFont.truetype("consola.ttf", 22)
    except OSError:
        fonte = ImageFont.load_default()
    linhas = [
        "  FARMACIA FICTICIA DE TESTES LTDA", f"  CNPJ {caso.cnpj_farmacia}", "  RUA INVENTADA, 123 - RECIFE/PE",
        "-" * 40, "      CUPOM FISCAL ELETRONICO - SAT", "-" * 40,
        "ITEM COD  DESCRICAO", "     QTD UN  VL UNIT     VL ITEM",
    ]
    for n, item in enumerate(caso.itens, 1):
        linhas.append(f"{n:03d} 7891 {item.produto[:28]}")
        linhas.append(f"     {item.quantidade} {item.unidade}  x {item.valor_unitario:9.2f} {item.total:11.2f}".replace(".", ","))
    total = sum(i.total for i in caso.itens)
    linhas += ["-" * 40, f"TOTAL R$ {total:29.2f}".replace(".", ","), f"DINHEIRO {total:28.2f}".replace(".", ","),
               "-" * 40, f"CPF DO CONSUMIDOR: {caso.cpf_autor}", f"{caso.data_nf} 14:32:07", "", "  OBRIGADO PELA PREFERENCIA"]
    img = Image.new("L", (520, 40 + 30 * len(linhas)), 250)
    d = ImageDraw.Draw(img)
    for i, l in enumerate(linhas):
        d.text((14, 20 + 30 * i), l, fill=rng.randint(60, 120), font=fonte)  # tinta térmica apagada
    img = img.filter(ImageFilter.GaussianBlur(0.7)).rotate(rng.uniform(-2.5, 2.5), fillcolor=235, expand=True)
    return img.convert("RGB")


def para_pdf(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=60)
    doc = pymupdf.open()
    w, h = img.size
    escala = 595 / max(w, h) * (842 / 595 if h > w else 1)
    pagina = doc.new_page(width=w * escala, height=h * escala)
    pagina.insert_image(pagina.rect, stream=buf.getvalue())
    return doc.tobytes()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sem-modelo", action="store_true")
    args = ap.parse_args()

    from app import classificador, pdf
    from app.extrator import extrair
    from app.llm import Ollama

    rng = random.Random(5)
    caso = gerar.caso_ficticio()
    nf = pagina_nf(caso)
    foto = foto_celular(nf, rng)
    variantes = {
        "nf_foto_celular": foto,
        "nf_foto_deitada": foto.rotate(90, expand=True),
        "cupom_fiscal": cupom_fiscal(caso, rng),
    }
    SAIDA.mkdir(parents=True, exist_ok=True)
    modelo = None if args.sem_modelo else Ollama()
    esperado = [(i.quantidade, gerar.brl(i.total)) for i in caso.itens]
    for nome, img in variantes.items():
        img.save(SAIDA / f"{nome}.jpg", quality=80)
        conteudo = para_pdf(img)
        t0 = time.perf_counter()
        paginas = pdf.ler_paginas(conteudo)
        docs = classificador.separar(paginas)
        r = extrair(docs, modelo)
        obtido = [(p.quantidade.valor, p.valor.valor) for p in r.farmaceutico.produtos]
        trecho = " ".join(paginas[0].texto.split())[:160]
        print(f"\n=== {nome} ({time.perf_counter() - t0:.0f} s) ===")
        print(f"  tipo: {[d.tipo for d in docs]}")
        print(f"  OCR (início): {trecho!r}")
        print(f"  itens obtidos: {obtido}  esperado: {[(str(q), v) for q, v in esperado]}")
        print(f"  data custeio: {[p.data_custeio.valor for p in r.farmaceutico.produtos]}  situações: "
              f"{[p.valor.situacao.value for p in r.farmaceutico.produtos]}")
        for a in r.avisos:
            print(f"  aviso: {a}")
    print(f"\nImagens em {SAIDA}")


if __name__ == "__main__":
    main()
