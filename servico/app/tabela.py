"""Recorta da nota fiscal só a tabela de produtos, para o modelo ler menos (e responder mais rápido).

Na dúvida, devolve o texto inteiro: sem cabeçalho reconhecido, ou trecho sem nenhum valor.
"""
from __future__ import annotations

import re
import unicodedata

INICIO = [r"dados dos? produtos?", r"descri\w*.{0,80}\b(qtd|qtde|quant|unit)", r"\b(item|cod\w*)\b.{0,40}descri"]
FIM = [r"dados adicionais", r"informacoes complementares", r"calculo do issqn", r"reservado ao fisco",
       r"valor total da nota", r"^\s*(valor )?total\s*(r\$)?\s*[\d.]+,\d{2}"]
RE_VALOR = re.compile(r"\d,\d{2}")
LINHAS_ANTES = 1   # o cabeçalho das colunas às vezes quebra em duas linhas


def _normalizar(linha: str) -> str:
    return unicodedata.normalize("NFKD", linha.lower()).encode("ascii", "ignore").decode()


def trecho_dos_produtos(texto: str) -> str:
    linhas = texto.splitlines()
    normais = [_normalizar(x) for x in linhas]
    trechos: list[str] = []
    i = 0
    while i < len(linhas):
        if not any(re.search(p, normais[i]) for p in INICIO):
            i += 1
            continue
        fim = i + 1
        while fim < len(linhas) and not any(re.search(p, normais[fim]) for p in FIM):
            fim += 1
        # leva junto a linha do fim: ajuda o modelo a saber onde a tabela acaba
        trechos.append("\n".join(linhas[max(0, i - LINHAS_ANTES):fim + 1]))
        i = fim + 1
    recorte = "\n".join(trechos)
    return recorte if RE_VALOR.search(recorte) else texto
