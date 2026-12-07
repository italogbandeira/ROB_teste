"""Decide, pelo nome do documento no SEI, o que não precisa ser lido.

Base: POP GTJ Ressarcimento, item 3.1.4: não é necessário enviar peças de defesa
nem recursos. Procurações e certidões de intimação também ficam de fora, porque
não estão na lista de documentos do item 3.1.3.

A regra é conservadora: só pula o que o nome diz claramente que é dispensável.
Sem índice no PDF, ou com nome genérico ("Anexo"), o documento é lido.
"""
from __future__ import annotations

import re
import unicodedata

import pymupdf as fitz

# Nome com qualquer um destes é sempre lido, mesmo que também cite algo dispensável.
PERTINENTES = [
    r"\boficio\b", r"\bdecis", r"\bsentenca\b", r"\bliminar\b", r"peticao inicial", r"\bbloqueio\b",
    r"sisbajud", r"bacenjud", r"\balvara\b", r"nota fiscal", r"\bdanfe\b", r"\blaudo\b", r"\brelatorio\b",
    r"\breceit", r"\bprescri", r"\borcamento\b", r"\bcomprovante", r"\bdeclaracao\b", r"\bempenho\b",
    r"\binvoice\b", r"proposta comercial", r"\bcambio\b", r"\bpessoa(l|is)\b", r"\bidentidade\b", r"\brg\b", r"\bcpf\b", r"\bresidencia\b", r"\bdespacho\b",
]
DISPENSAVEIS = [
    r"\bcontestacao\b", r"\bapelacao\b", r"\bagravo\b", r"\bembargos\b", r"\brecurso\b", r"contrarrazoes",
    r"\bprocuracao\b", r"substabelecimento", r"\bintimacao\b", r"\bcitacao\b", r"ato ordinatorio",
    r"certidao de (publicacao|decurso|juntada|transito)",
]
RE_NUMERO_SEI_DOC = re.compile(r"\((\d{6,})\)")


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.replace("_", " ").split())


def dispensavel(titulo: str) -> bool:
    nome = _normalizar(titulo)
    if any(re.search(p, nome) for p in PERTINENTES):
        return False
    return any(re.search(p, nome) for p in DISPENSAVEIS)


def _rodape_de_outro_documento(pagina: "fitz.Page", titulo: str) -> bool:
    """O SEI repete nome e número do documento no rodapé. Se não bate com o índice, não pula."""
    esperado = RE_NUMERO_SEI_DOC.findall(titulo)
    if not esperado:
        return False
    rodape = " ".join(b[4] for b in pagina.get_text("blocks") if b[6] == 0 and b[1] >= pagina.rect.height * 0.93)
    achados = RE_NUMERO_SEI_DOC.findall(rodape)
    return bool(achados) and esperado[-1] not in achados


def ignorados(pdf: bytes) -> list[dict]:
    """[{titulo, paginas}] dos documentos que não precisam ser lidos."""
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        # só o primeiro nível: marcadores internos de um anexo não são documentos do SEI
        indice = [(titulo, pagina) for nivel, titulo, pagina in doc.get_toc() if nivel == 1 and pagina >= 1]
        inicios = sorted({pagina for _t, pagina in indice})
        resultado = []
        for inicio, fim in zip(inicios, inicios[1:] + [doc.page_count + 1]):
            titulos = [t for t, p in indice if p == inicio]
            if not all(dispensavel(t) for t in titulos):
                continue
            paginas = [n for n in range(inicio, fim) if not _rodape_de_outro_documento(doc[n - 1], titulos[0])]
            if paginas:
                resultado.append({"titulo": titulos[0], "paginas": paginas})
        return resultado
