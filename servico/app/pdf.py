"""Lê o PDF gerado pelo SEI: texto direto nas páginas digitais, OCR nas escaneadas."""
from __future__ import annotations

import io
import os
import re
import subprocess
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass

import pymupdf as fitz

MIN_CARACTERES_TEXTO = 40  # abaixo disso a página é tratada como imagem
DPI_OCR = 300
MAX_LADO_PX = 3600       # página gigante (foto, planta) é reduzida: um A4 a 300 dpi tem 3508
MAX_TRABALHADORES = 8    # medido: 8 lê ~3x mais rápido que 1 com 2 GB; 12 quase não ganha e usa 3 GB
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
    falhou: bool = False  # o OCR não conseguiu ler: o texto desta página está vazio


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
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},  # um núcleo por tesseract: quem paraleliza somos nós
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if r.returncode != 0:
        raise ErroOCR(r.stderr.decode("utf-8", "replace")[:300])
    return r.stdout.decode("utf-8", "replace")


def _ocr_imagem(imagem) -> str:
    return _tesseract(imagem, "-l", "por", "--psm", "6")


def _renderizar(pagina: "fitz.Page") -> bytes:
    lado = max(pagina.rect.width, pagina.rect.height)
    return pagina.get_pixmap(dpi=int(min(DPI_OCR, MAX_LADO_PX * 72 / lado))).tobytes("png")


def _ocr(pagina: "fitz.Page") -> str:
    return _ocr_png(_renderizar(pagina))


def _ocr_png(png: bytes) -> str:
    from PIL import Image

    imagem = Image.open(io.BytesIO(png))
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


def _trabalhadores() -> int:
    """Quantas páginas passam pelo OCR ao mesmo tempo: os núcleos do processador, menos dois para o resto."""
    try:
        forcado = int(os.environ.get("AGENTE_OCR_PARALELO", ""))
    except ValueError:
        forcado = 0
    return forcado if forcado > 0 else max(1, min((os.cpu_count() or 2) - 2, MAX_TRABALHADORES))


def _ocr_seguro(png: bytes) -> str | None:
    """None quando o OCR falha ou passa do tempo: uma página ruim não pode derrubar o processo inteiro."""
    try:
        return _ocr_png(png)
    except Exception:  # noqa: BLE001 - ErroOCR, tempo esgotado, imagem corrompida...
        return None


def ler_paginas(pdf: bytes, pular: set[int] | frozenset = frozenset(), avanco=None,
                trabalhadores: int | None = None) -> list[Pagina]:
    """`pular`: páginas de documentos dispensáveis; ficam fora, sem gastar OCR.
    `avanco(lidas, total)` é chamado no começo e a cada página pronta.
    As páginas escaneadas passam pelo OCR em paralelo; o PDF em si só é tocado por esta thread."""
    n = trabalhadores or _trabalhadores()
    prontas: dict[int, Pagina] = {}
    pendentes: dict = {}  # futuro -> (número da página, texto que já havia)

    with fitz.open(stream=pdf, filetype="pdf") as doc, ThreadPoolExecutor(n) as pool:
        total = sum(1 for i in range(1, doc.page_count + 1) if i not in pular)
        if avanco:
            avanco(0, total)

        def colher(limite: int) -> None:
            while len(pendentes) > limite:
                feitos, _ = wait(pendentes, return_when=FIRST_COMPLETED)
                for futuro in feitos:
                    numero, antes = pendentes.pop(futuro)
                    lido = futuro.result()
                    prontas[numero] = Pagina(numero, antes + (lido or ""), ocr=True, falhou=lido is None)
                    if avanco:
                        avanco(len(prontas), total)

        for i, pagina in enumerate(doc, start=1):
            if i in pular:
                continue
            texto = pagina.get_text("text") or ""
            conteudo = _texto_sem_rodape(pagina)
            imagem = _fracao_imagem(pagina)
            sem_texto = len(conteudo) < MIN_CARACTERES_TEXTO
            if sem_texto and (imagem > 0.01 or len(texto.strip()) < MIN_CARACTERES_TEXTO):
                antes = ""  # página escaneada: o OCR já enxerga o carimbo junto
            elif imagem >= IMAGEM_GRANDE and len(conteudo) < TEXTO_DE_SOBRA:
                antes = texto + "\n"
            else:
                prontas[i] = Pagina(i, texto, ocr=False)
                if avanco:
                    avanco(len(prontas), total)
                continue
            pendentes[pool.submit(_ocr_seguro, _renderizar(pagina))] = (i, antes)
            colher(2 * n - 1)  # no máximo 2n imagens na memória
        colher(0)
    return [prontas[i] for i in sorted(prontas)]


def reler_com_ocr(pdf: bytes, paginas: list[Pagina]) -> None:
    """Acrescenta ao texto o que o OCR enxerga na página (carimbos e assinaturas em imagem)."""
    if not paginas:
        return
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        for p in paginas:
            lido = _ocr_seguro(_renderizar(doc[p.numero - 1]))
            p.texto += "\n" + (lido or "")
            p.ocr, p.falhou = True, p.falhou or lido is None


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
