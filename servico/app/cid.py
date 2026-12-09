"""CID-10: descrição do código e sugestão a partir do nome da doença escrito nos documentos.

A tabela vem de ferramentas/cid10.py (CID-10 do DATASUS, dados públicos). Tudo aqui é só
sugestão: quem escolhe o código, principalmente a subdivisão (J44.0, J44.1...), é o médico.
"""
from __future__ import annotations

import csv
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path

PLANILHA = Path(__file__).parent / "dados" / "cid10.csv"
EDICAO = "CID-10 DATASUS"
# siglas e nomes comuns que a tabela oficial não tem escritos assim
APELIDOS = {
    "dpoc": "J44", "doenca pulmonar obstrutiva cronica": "J44", "enfisema pulmonar": "J43",
    "bronquite cronica": "J42", "asma": "J45", "avc": "I64", "acidente vascular cerebral": "I64",
    "insuficiencia cardiaca": "I50", "insuficiencia renal cronica": "N18", "hipertensao arterial": "I10",
    "diabetes mellitus tipo 2": "E11", "diabetes mellitus tipo 1": "E10", "esclerose multipla": "G35",
    "doenca de alzheimer": "G30", "doenca de parkinson": "G20", "artrite reumatoide": "M06",
    "lupus eritematoso sistemico": "M32", "doenca de crohn": "K50", "retocolite ulcerativa": "K51",
    "fibrose cistica": "E84", "atrofia muscular espinhal": "G12", "epilepsia": "G40",
}


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sem_acento).split())


@lru_cache(maxsize=1)
def _tabela() -> dict[str, str]:
    with PLANILHA.open(encoding="utf-8-sig", newline="") as f:
        return {l["codigo"]: l["descricao"] for l in csv.DictReader(f, delimiter=";")}


@lru_cache(maxsize=1)
def _nomes() -> list[tuple[re.Pattern, str]]:
    """Expressão por nome de doença (só as categorias de 3 caracteres; nome com 2+ palavras)."""
    nomes = dict(APELIDOS)
    for codigo, descricao in _tabela().items():
        nome = _normalizar(descricao)
        if "." not in codigo and len(nome.split()) >= 2 and len(nome) >= 12:
            nomes.setdefault(nome, codigo)
    return [(re.compile(rf"\b{re.escape(n)}\b"), c) for n, c in sorted(nomes.items(), key=lambda x: -len(x[0]))]


def descricao(codigo: str | None) -> str | None:
    """Descrição oficial do código; se a subdivisão não existe, a da categoria."""
    if not codigo:
        return None
    tabela = _tabela()
    return tabela.get(codigo.upper())


def sugerir(texto: str) -> tuple[str, str] | None:
    """(código da categoria, nome da doença como achado no texto) para a doença citada mais vezes."""
    base = _normalizar(texto)
    vezes: Counter[str] = Counter()
    for padrao, codigo in _nomes():
        if n := len(padrao.findall(base)):
            vezes[codigo] += n
            base = padrao.sub(" ", base)  # nome mais longo já consumiu o trecho
    if not vezes:
        return None
    codigo = vezes.most_common(1)[0][0]
    return codigo, _tabela().get(codigo, "")
