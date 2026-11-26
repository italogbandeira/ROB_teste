"""Lê o PDF gerado pelo SEI: texto direto nas páginas digitais, OCR nas escaneadas."""
from __future__ import annotations

import io
import re
import subprocess
from dataclasses import dataclass

import pymupdf as fitz

MIN_CARACTERES_TEXTO = 40  # abaixo disso a página é tratada como imagem
DPI_OCR = 300


class ErroOCR(RuntimeError):
    pass


@dataclass
class Pagina:
    numero: int          # começa em 1
    texto: str
    ocr: bool


_PALAVRA = re.compile(r"^[A-Za-zÀ-ÿ]{3,}$")
_VOGAL = re.compile(r"[aeiouáéíóúâêôãõAEIOUÁÉÍÓÚÂÊÔÃÕ]")
QUALIDADE_MINIMA = 0.45


def qualidade(texto: str) -> float:
    """Fração dos pedaços que parecem palavras de verdade. Texto de OCR de página torta dá perto de 0."""
    pedacos = texto.split()
    if not pedacos:
        return 0.0
    boas = sum(1 for p in pedacos if _PALAVRA.match(p.strip(".,:;()")) and _VOGAL.search(p))
    return boas / len(pedacos)


def _tesseract(imagem, *opcoes: str) -> str:
    """Passa a imagem pela memória (stdin/stdout). O pytesseract gravaria a página num arquivo temporário."""
    import pytesseract

    png = io.BytesIO()
    imagem.save(png, "PNG")
    r = subprocess.run(
        [pytesseract.pytesseract.tesseract_cmd, "stdin", "stdout", *opcoes],
        input=png.getvalue(), capture_output=True, timeout=180,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if r.returncode != 0:
        raise ErroOCR(r.stderr.decode("utf-8", "replace")[:300])
    return r.stdout.decode("utf-8", "replace")


def _ocr_imagem(imagem) -> str:
    return _tesseract(imagem, "-l", "por", "--psm", "6")


def _ocr(pagina: "fitz.Page") -> str:
    from PIL import Image

    pix = pagina.get_pixmap(dpi=DPI_OCR)
    imagem = Image.open(io.BytesIO(pix.tobytes("png")))
    texto = _ocr_imagem(imagem)
    if qualidade(texto) >= QUALIDADE_MINIMA:
        return texto

    # Página deitada ou de cabeça para baixo (foto de celular): tenta endireitar.
    angulos: list[int] = []
    try:
        osd = _tesseract(imagem, "--psm", "0")
        if m := re.search(r"Rotate: (\d+)", osd):
            angulos.append(int(m.group(1)))
    except ErroOCR:
        pass  # pouca letra para o detector: testa os ângulos um a um
    angulos += [a for a in (90, 180, 270) if a not in angulos]

    melhor, nota = texto, qualidade(texto)
    for angulo in angulos:
        if angulo == 0:
            continue
        tentativa = _ocr_imagem(imagem.rotate(-angulo, expand=True))
        q = qualidade(tentativa)
        if q > nota:
            melhor, nota = tentativa, q
        if nota >= QUALIDADE_MINIMA:
            break
    return melhor


def ler_paginas(pdf: bytes) -> list[Pagina]:
    paginas: list[Pagina] = []
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        for i, pagina in enumerate(doc, start=1):
            texto = pagina.get_text("text") or ""
            if len(texto.strip()) >= MIN_CARACTERES_TEXTO:
                paginas.append(Pagina(i, texto, ocr=False))
            else:
                paginas.append(Pagina(i, _ocr(pagina), ocr=True))
    return paginas


def sumario(pdf: bytes) -> list[tuple[str, int]]:
    """Marcadores do PDF (título, página), quando o SEI os inclui."""
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        return [(titulo, pagina) for _nivel, titulo, pagina in doc.get_toc()]
