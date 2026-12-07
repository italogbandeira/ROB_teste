"""Lê o PDF gerado pelo SEI: texto direto nas páginas digitais, OCR nas escaneadas."""
from __future__ import annotations

import io
import re
import subprocess
from dataclasses import dataclass

import pymupdf as fitz

MIN_CARACTERES_TEXTO = 40  # abaixo disso a página é tratada como imagem
DPI_OCR = 300
FAIXA_RODAPE = 0.93      # abaixo disso fica o carimbo do SEI ("... SEI nº / pg. N")
IMAGEM_GRANDE = 0.20     # fração da página: card, foto ou comprovante colado
TEXTO_DE_SOBRA = 600     # com imagem grande e menos texto que isso, lê a imagem também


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


def _texto_sem_rodape(pagina: "fitz.Page") -> str:
    """O SEI carimba todo documento no rodapé, até os escaneados: isso não é o conteúdo da página."""
    limite = pagina.rect.height * FAIXA_RODAPE
    return "".join(b[4] for b in pagina.get_text("blocks") if b[6] == 0 and b[1] < limite).strip()


def _fracao_imagem(pagina: "fitz.Page") -> float:
    area = sum((fitz.Rect(i["bbox"]) & pagina.rect).get_area() for i in pagina.get_image_info())
    return min(area / pagina.rect.get_area(), 1.0)


def ler_paginas(pdf: bytes, pular: set[int] | frozenset = frozenset(), avanco=None) -> list[Pagina]:
    """`pular`: páginas de documentos dispensáveis; ficam fora, sem gastar OCR.
    `avanco(lidas, total)` é chamado antes da primeira página e depois de cada uma."""
    paginas: list[Pagina] = []
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        total = sum(1 for i in range(1, doc.page_count + 1) if i not in pular)
        for i, pagina in enumerate(doc, start=1):
            if i in pular:
                continue
            if avanco:
                avanco(len(paginas), total)
            texto = pagina.get_text("text") or ""
            conteudo = _texto_sem_rodape(pagina)
            imagem = _fracao_imagem(pagina)
            sem_texto = len(conteudo) < MIN_CARACTERES_TEXTO
            if sem_texto and (imagem > 0.01 or len(texto.strip()) < MIN_CARACTERES_TEXTO):
                # página escaneada: o OCR já enxerga o carimbo junto
                paginas.append(Pagina(i, _ocr(pagina), ocr=True))
            elif imagem >= IMAGEM_GRANDE and len(conteudo) < TEXTO_DE_SOBRA:
                paginas.append(Pagina(i, texto + "\n" + _ocr(pagina), ocr=True))
            else:
                paginas.append(Pagina(i, texto, ocr=False))
    if avanco:
        avanco(len(paginas), total)
    return paginas


def reler_com_ocr(pdf: bytes, paginas: list[Pagina]) -> None:
    """Acrescenta ao texto o que o OCR enxerga na página (carimbos e assinaturas em imagem)."""
    if not paginas:
        return
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        for p in paginas:
            p.texto += "\n" + _ocr(doc[p.numero - 1])
            p.ocr = True


_CARIMBO = re.compile(r"SEI\s+(\d{10}\.\d{6}/\d{4}-\d{2})\s*/\s*pg", re.I)


def numero_do_carimbo(pdf: bytes) -> tuple[str, int] | None:
    """(nº do processo, página) pelo carimbo do rodapé. Documentos citam outros processos; o carimbo, não."""
    achados: dict[str, list[int]] = {}
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        for i, pagina in enumerate(doc, start=1):
            limite = pagina.rect.height * FAIXA_RODAPE
            rodape = " ".join(b[4] for b in pagina.get_text("blocks") if b[6] == 0 and b[1] >= limite)
            if m := _CARIMBO.search(rodape):
                achados.setdefault(m.group(1), []).append(i)
    if not achados:
        return None
    numero = max(achados, key=lambda n: len(achados[n]))
    return numero, achados[numero][0]


def documentos_do_indice(pdf: bytes) -> list[tuple[str, int]]:
    """(nome, primeira página) dos documentos: só o primeiro nível do índice do SEI."""
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        return sorted(((t, p) for nivel, t, p in doc.get_toc() if nivel == 1 and p >= 1), key=lambda x: x[1])


def sumario(pdf: bytes) -> list[tuple[str, int]]:
    """Marcadores do PDF (título, página), quando o SEI os inclui."""
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        return [(titulo, pagina) for _nivel, titulo, pagina in doc.get_toc()]
