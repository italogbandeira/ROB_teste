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
                     r"nota fiscal de consumidor", r"\bsat\b.{0,20}cupom|cupom.{0,20}\bsat\b",
                     r"commercial\s+(invoice|no\b)", r"unit price[\s\S]{0,40}total price"]),
    ("sisbajud", [r"\bsisbajud\b", r"bloqueio de valores"]),
    ("peticao_inicial", [r"peti[cç][aã]o inicial", r"excelent[ií]ssimo"]),
    ("decisao_liminar", [r"decis[aã]o liminar", r"defiro a liminar"]),
    # "despacho" fica de fora: no SEI quase sempre é administrativo, não judicial
    ("decisao_judicial", [r"\bsenten[cç]a\b", r"\bdecis[aã]o\b"]),
    ("oficio_pge", [r"procuradoria geral do estado", r"\bpge\b"]),
    ("prescricao", [r"\breceitu[aá]rio\b", r"prescri[cç][aã]o m[eé]dica", r"\buso cont[ií]nuo\b"]),
    ("laudo", [r"\blaudo\b", r"relat[oó]rio m[eé]dico"]),
    ("orcamento", [r"\bor[cç]amento\b", r"proposta comercial", r"pro[ -]?forma"]),
    ("comprovante_entrega", [r"comprovante de entrega", r"recebi (os|o) medicamento"]),
    ("comprovante_gastos", [r"comprovante de (pagamento|gastos)", r"\brecibo\b"]),
    ("documentos_pessoais", [r"carteira de identidade", r"registro geral", r"cadastro de pessoas f[ií]sicas"]),
]


# Nomes de documento na árvore do SEI são curtos: aceitam termos que, no meio de um texto, não bastariam.
PADROES_DE_NOME: list[tuple[str, str]] = [
    ("nota_fiscal", r"nota fiscal|\bdanfe\b|\bnf-?e?\b|cupom|\binvoice\b"),
    ("prescricao", r"\breceita\b|\bprescri"),
    ("documentos_pessoais", r"documentos? pesso|identidade|\brg\b|\bcpf\b|residencia"),
]


# proposta não é compra, mesmo que o nome na árvore diga "nota fiscal" ou "comprovante"
RE_PROPOSTA = re.compile(r"proposta comercial|pro[ -]?forma")


def tipo_do_nome(titulo: str) -> str | None:
    nome = _normalizar(titulo).replace("_", " ")
    if re.search(r"despacho|\boficio\b", nome):  # citam outros documentos no nome
        return tipo_do_texto(titulo)
    # "Comprovante de gastos (nota fiscal)" é nota fiscal: é dela que saem produtos e valores
    if re.search(PADROES_DE_NOME[0][1], nome) and not re.search(r"decis|sentenca|peticao", nome):
        return "nota_fiscal"
    return tipo_do_texto(titulo) or next((t for t, p in PADROES_DE_NOME if re.search(p, nome)), None)


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


_PADROES_NORM = [(tipo, [re.compile(_normalizar(p)) for p in ps]) for tipo, ps in PADROES]


def tipo_do_texto(texto: str) -> str | None:
    # só olha o começo da página: é onde fica o título do documento
    trecho = _normalizar(texto[:600])
    if RE_PROPOSTA.search(trecho) and not re.search(r"peticao|decisao|sentenca", trecho):
        return "orcamento"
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
    texto_da_pagina = {p.numero: p.texto for p in paginas}
    inicio_tipo: dict[int, str] = {}
    for titulo, pagina in marcadores or []:
        tipo = tipo_do_nome(titulo)
        if tipo is None and not re.search(r"despacho|\boficio\b", _normalizar(titulo)):
            # nome que não diz o tipo: olha o começo do conteúdo. Com nome genérico ("Anexo (123)")
            # vale qualquer tipo; nos demais, só uma nota fiscal, que não se confunde
            do_conteudo = tipo_do_texto(texto_da_pagina.get(pagina, ""))
            if do_conteudo == "nota_fiscal" or re.search(r"anexo|documento|arquivo|digitaliza", _normalizar(titulo)):
                tipo = do_conteudo
        # o ofício da PGE entra na árvore como "GOVPE - Ofício N": só o conteúdo diz de quem é
        if tipo is None and re.search(r"\boficio\b", _normalizar(titulo)):
            corpo = _normalizar(texto_da_pagina.get(pagina, ""))
            if re.search(r"procuradoria[ -]+geral do estado|\bpge\b", corpo) and "ressarc" in corpo:
                tipo = "oficio_pge"
        if tipo in {None, "nota_fiscal", "comprovante_gastos"} and RE_PROPOSTA.search(
                _normalizar(texto_da_pagina.get(pagina, "")[:600])):
            tipo = "orcamento"
        inicio_tipo[pagina] = tipo or "outro"

    docs: list[DocumentoSeparado] = []
    for pagina in paginas:
        tipo = inicio_tipo.get(pagina.numero) if inicio_tipo else tipo_do_texto(pagina.texto)
        if tipo is None and docs:
            docs[-1].paginas.append(pagina)
            continue
        docs.append(DocumentoSeparado(tipo or "outro", [pagina]))
    return docs
