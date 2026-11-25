"""Separa o PDF do processo em documentos e diz o tipo de cada um.

1. Se o PDF tiver marcadores (o SEI costuma usar o nome do documento), usa eles.
2. Senão, procura palavras-chave em cada página. Página sem palavra-chave
   continua o documento anterior.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .pdf import Pagina

# tipo interno -> item do "Checklist Documental Obrigatório" no SICI
CHECKLIST = {
    "oficio_pge": "Ofício PGE",
    "prescricao": "Prescrição Médica",
    "nota_fiscal": "Nota Fiscal",
    "laudo": "Laudo Médico",
    "decisao_judicial": "Decisões Judiciais",
    "orcamento": "Orçamento",
    "sisbajud": "SISBAJUD",
    "documentos_pessoais": "Documentos Pessoais",
    "comprovante_gastos": "Comprovante de Gastos",
    "peticao_inicial": "Petição Inicial",
    "decisao_liminar": "Decisão Liminar",
    "comprovante_entrega": "Comprovante de Entrega",
}

# Ordem importa: o primeiro padrão que casar vence.
PADROES: list[tuple[str, list[str]]] = [
    ("nota_fiscal", [r"\bdanfe\b", r"nota fiscal eletr", r"chave de acesso", r"cupom fiscal", r"\bnfc-?e\b",
                     r"nota fiscal de consumidor", r"\bsat\b.{0,20}cupom|cupom.{0,20}\bsat\b"]),
    ("sisbajud", [r"\bsisbajud\b", r"bloqueio de valores"]),
    ("peticao_inicial", [r"peti[cç][aã]o inicial", r"excelent[ií]ssimo"]),
    ("decisao_liminar", [r"decis[aã]o liminar", r"defiro a liminar"]),
    # "despacho" fica de fora: no SEI quase sempre é administrativo, não judicial
    ("decisao_judicial", [r"\bsenten[cç]a\b", r"\bdecis[aã]o\b"]),
    ("oficio_pge", [r"procuradoria geral do estado", r"\bpge\b"]),
    ("prescricao", [r"\breceitu[aá]rio\b", r"prescri[cç][aã]o m[eé]dica", r"\buso cont[ií]nuo\b"]),
    ("laudo", [r"\blaudo\b", r"relat[oó]rio m[eé]dico"]),
    ("orcamento", [r"\bor[cç]amento\b"]),
    ("comprovante_entrega", [r"comprovante de entrega", r"recebi (os|o) medicamento"]),
    ("comprovante_gastos", [r"comprovante de (pagamento|gastos)", r"\brecibo\b"]),
    ("documentos_pessoais", [r"carteira de identidade", r"registro geral", r"cadastro de pessoas f[ií]sicas"]),
]


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


_PADROES_NORM = [(tipo, [re.compile(_normalizar(p)) for p in ps]) for tipo, ps in PADROES]


def tipo_do_texto(texto: str) -> str | None:
    # só olha o começo da página: é onde fica o título do documento
    trecho = _normalizar(texto[:600])
    for tipo, padroes in _PADROES_NORM:
        if any(p.search(trecho) for p in padroes):
            return tipo
    return None


@dataclass
class DocumentoSeparado:
    tipo: str
    paginas: list[Pagina] = field(default_factory=list)

    @property
    def texto(self) -> str:
        return "\n".join(p.texto for p in self.paginas)

    @property
    def ocr(self) -> bool:
        return any(p.ocr for p in self.paginas)


def separar(paginas: list[Pagina], marcadores: list[tuple[str, int]] | None = None) -> list[DocumentoSeparado]:
    inicio_tipo: dict[int, str] = {}
    for titulo, pagina in marcadores or []:
        inicio_tipo[pagina] = tipo_do_texto(titulo) or "outro"

    docs: list[DocumentoSeparado] = []
    for pagina in paginas:
        tipo = inicio_tipo.get(pagina.numero) if inicio_tipo else tipo_do_texto(pagina.texto)
        if tipo is None and docs:
            docs[-1].paginas.append(pagina)
            continue
        docs.append(DocumentoSeparado(tipo or "outro", [pagina]))
    return docs
