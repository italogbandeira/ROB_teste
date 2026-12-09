"""Nome comercial -> princípio ativo, pela lista de preços CMED/Anvisa (planilha local, sem internet).

A planilha vem de ferramentas/cmed.py. Só cobre medicamento com registro: importação sem
registro continua sem resposta, e isso não quer dizer nada sobre o remédio.
"""
from __future__ import annotations

import csv
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

PLANILHA = Path(__file__).parent / "dados" / "medicamentos.csv"
EDICAO = "CMED/Anvisa"
MIN_LETRAS = 5  # marca curta demais bate em palavra comum da nota


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sem_acento).split())


@lru_cache(maxsize=1)
def _marcas() -> dict[str, set[str]]:
    marcas: dict[str, set[str]] = {}
    with PLANILHA.open(encoding="utf-8-sig", newline="") as f:
        for linha in csv.DictReader(f, delimiter=";"):
            marca = _normalizar(linha["produto"])
            if len(marca.replace(" ", "")) >= MIN_LETRAS:
                marcas.setdefault(marca, set()).add(linha["substancia"].strip())
    return marcas


def principio_ativo(produto: str | None) -> tuple[str, str] | None:
    """(marca encontrada, princípio ativo) ou None. Marca com mais de um princípio ativo
    diferente (ambígua) não responde."""
    if not produto:
        return None
    palavras = _normalizar(produto).split()
    marcas = _marcas()
    for tamanho in (3, 2, 1):  # a marca mais longa primeiro
        for i in range(len(palavras) - tamanho + 1):
            marca = " ".join(palavras[i:i + tamanho])
            if marca in marcas:
                substancias = marcas[marca]
                if len(substancias) != 1:
                    return None
                ativo = next(iter(substancias)).lower().replace(";", " + ")
                return marca.upper(), ativo
    return None
