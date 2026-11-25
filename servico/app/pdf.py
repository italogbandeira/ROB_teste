"""Lê o PDF gerado pelo SEI: texto direto nas páginas digitais, OCR nas escaneadas."""
from __future__ import annotations

from dataclasses import dataclass

import pymupdf as fitz

MIN_CARACTERES_TEXTO = 40  # abaixo disso a página é tratada como imagem
DPI_OCR = 300


@dataclass
class Pagina:
    numero: int          # começa em 1
    texto: str
    ocr: bool


def _ocr(pagina: "fitz.Page") -> str:
    import io

    import pytesseract
    from PIL import Image

    pix = pagina.get_pixmap(dpi=DPI_OCR)
    imagem = Image.open(io.BytesIO(pix.tobytes("png")))
    return pytesseract.image_to_string(imagem, lang="por", config="--psm 6")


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
