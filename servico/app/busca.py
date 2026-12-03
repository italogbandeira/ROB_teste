"""Escolhe os trechos do processo que vão para o modelo responder uma pergunta.

1. Se a pergunta cita uma página ("veja a página 24"), vai essa página.
2. Senão, o processo é cortado em trechos curtos. Vale mais o trecho que tem a
   CARA da resposta (um código CID, um CPF, um valor em R$...) do que o que só
   repete as palavras da pergunta.
3. Mandar trechos, e não páginas inteiras, deixa o modelo mais rápido.
"""
from __future__ import annotations

import math
import re
import unicodedata

from .pdf import Pagina

LIMITE_TEXTO = 9000   # caracteres enviados ao modelo: menos texto, resposta mais rápida
TAMANHO_TRECHO = 700
MAX_POR_PAGINA = 3    # para uma página só não ocupar tudo
COMUNS = set("que qual quais quem como onde quando para por com uma dos das nos nas pelo pela sobre foi ser são sao "
             "tem esse essa este esta isso processo documento documentos veja pagina paginas esta la acredito "
             "consulte outras entao nao apenas informado informada informar sabe acordo".split())

# (o que a pergunta pede, a cara da resposta no texto, outras palavras que ajudam)
INTENCOES: list[tuple[str, str, str]] = [
    (r"\bcid\b|diagnostic|doenca|enfermidade", r"\bcid\b.{0,15}?\b[a-z]\d{2}\b", "cid diagnostico neoplasia"),
    (r"\bcrm\b|medic[oa]\b", r"\bcrm\b.{0,15}?\d{3,}", "crm medico"),
    (r"\bcpf\b", r"\b\d{3}\.?\d{3}\.?\d{3}-\d{2}\b", "cpf"),
    (r"\bcnpj\b", r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b", "cnpj"),
    (r"valor|quanto|total|preco|custo|gasto|bloque", r"r\$ ?\d", "valor total bloqueio nota"),
    (r"quantidade|quant[oa]s|caixas?|medicamento|remedio|farmaco",
     r"\b\d+ ?(caixas?|cx|frascos?|ampolas?|comprimidos?|capsulas?|unidades?)\b|\b\d+ ?mg\b",
     "caixa frasco comprimido capsula mg quantidade"),
    (r"recorrenc|frequenc|posologia|\bdose\b|dosagem|quantas vezes|aplica|toma",
     r"a cada \d+|\d+ ?x? ?(ao|por) (dia|semana|mes)|de \d+ ?/ ?\d+ ?(h|horas|dias)|\b(mensal|semanal|diari)",
     "dose posologia ciclo dias uso receituario prescricao"),
    (r"\bdata\b|quando|que dia", r"\b\d{2}/\d{2}/\d{4}\b|\d{1,2} de [a-z]+ de \d{4}", "data"),
    (r"processo judicial|numero do processo|\bcnj\b", r"\b\d{7}-?\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}\b", "processo judicial"),
]


def normalizar(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()


def _palavras(texto: str) -> list[str]:
    return [p for p in re.findall(r"[a-z0-9]{3,}", normalizar(texto)) if p not in COMUNS]


def paginas_citadas(pergunta: str) -> list[int]:
    """'veja a página 24', 'pág. 3 e 5', 'páginas 10, 11'."""
    numeros: list[int] = []
    for m in re.finditer(r"\bpa?g(?:inas?|\.)? *(\d+(?:(?: *(?:,|e) *)\d+)*)", normalizar(pergunta)):
        numeros += [int(n) for n in re.findall(r"\d+", m.group(1))]
    return numeros


def _cortar(texto: str) -> list[str]:
    """Trechos de ~700 caracteres, cortando em fim de linha e repetindo a última linha no seguinte."""
    linhas: list[str] = []
    for linha in texto.splitlines():
        linhas += [linha[i:i + TAMANHO_TRECHO] for i in range(0, len(linha), TAMANHO_TRECHO)] or [""]
    trechos, atual = [], []
    for linha in linhas:
        if atual and sum(len(x) + 1 for x in atual) + len(linha) > TAMANHO_TRECHO:
            trechos.append("\n".join(atual))
            atual = atual[-1:] if len(atual[-1]) < 200 else []
        atual.append(linha)
    if "".join(atual).strip():
        trechos.append("\n".join(atual))
    return trechos


def escolher_paginas(paginas: list[Pagina], pergunta: str, limite: int = LIMITE_TEXTO,
                     anterior: str = "") -> list[Pagina]:
    """Páginas (às vezes só trechos delas) que vão para o modelo. `anterior`: última pergunta."""
    por_numero = {p.numero: p for p in paginas}
    citadas = [por_numero[n] for n in dict.fromkeys(paginas_citadas(pergunta)) if n in por_numero]
    if citadas:
        escolhidas, usado = [], 0
        for p in citadas:
            if escolhidas and usado + len(p.texto) > limite:
                break
            escolhidas.append(Pagina(p.numero, p.texto[:limite], p.ocr))
            usado += len(p.texto)
        return sorted(escolhidas, key=lambda p: p.numero)

    if sum(len(p.texto) for p in paginas) <= limite:
        return paginas

    trechos = [(p, i, t) for p in paginas for i, t in enumerate(_cortar(p.texto))]
    normais = [normalizar(t) for _p, _i, t in trechos]
    conteudo = [_palavras(t) for t in normais]

    atual, antes = normalizar(pergunta), normalizar(anterior)
    # pergunta de continuação ("e nas outras?") não diz o assunto: vale o da anterior
    pedidos = [x for x in INTENCOES if re.search(x[0], atual)] or [x for x in INTENCOES if antes and re.search(x[0], antes)]
    termos = {t: 1.0 for t in _palavras(antes)} if len(_palavras(atual)) < 2 else {}
    for _gatilho, _cara, extras in pedidos:
        termos.update({t: 0.5 for t in _palavras(extras)})
    termos.update({t: 1.0 for t in _palavras(atual)})
    # palavra que aparece em poucos trechos vale mais
    peso = {t: v * math.log(1 + len(trechos) / (1 + sum(t in c for c in conteudo))) for t, v in termos.items()}

    def nota(k: int) -> float:
        palavras = sum(peso[t] * min(conteudo[k].count(t), 3) for t in peso)
        cara = sum(bool(re.search(padrao, normais[k], re.S)) for _g, padrao, _e in pedidos)
        return palavras + 12 * cara

    notas = [nota(k) for k in range(len(trechos))]
    # empate (ex.: "do que trata o processo?"): o começo de cada página vem primeiro
    ordem = sorted(range(len(trechos)), key=lambda k: (-notas[k], trechos[k][1], trechos[k][0].numero))
    partes: dict[int, dict[int, str]] = {}
    usado = 0
    for k in ordem:
        p, i, texto = trechos[k]
        if usado + len(texto) > limite or len(partes.get(p.numero, {})) >= MAX_POR_PAGINA:
            continue
        partes.setdefault(p.numero, {})[i] = texto
        usado += len(texto)
    return [Pagina(n, "\n[...]\n".join(t for _i, t in sorted(partes[n].items())), por_numero[n].ocr)
            for n in sorted(partes)]
