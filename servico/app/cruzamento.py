"""Cruza o valor de cada nota fiscal com o comprovante de depósito e o SISBAJUD.

Dois documentos diferentes com o mesmo valor, até os centavos, quase nunca são erro de leitura.
Regras: só vale valor idêntico; cada comprovante confirma uma compra só; confirma o dinheiro,
e a quantidade só quando a conta da nota também fecha; na dúvida, fica "revisar".
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import combinations

from . import validadores as v
from .classificador import DocumentoSeparado
from .modelos import Produto, Situacao

# "R$ 2.200,00" (o OCR às vezes lê "RS") ou um número com ponto de milhar
RE_DINHEIRO = re.compile(r"R\s?[$S]\s*(\d{1,3}(?:\.\d{3})*,\d{2})(?!\d)|(?<![\d.,])(\d{1,3}(?:\.\d{3})+,\d{2})(?!\d)")
SOMA_NAO_FECHA = "Itens não somam o total da nota"  # só aparece quando quantidade × unitário confere


@dataclass
class Nota:
    pagina: int
    produtos: list[Produto]
    total: float | None  # o "valor total" impresso na nota, se foi lido


def _centavos(valor: float | None) -> int:
    return round(valor * 100) if valor else 0


def _reais(centavos: int) -> str:
    return v.formatar_valor(centavos / 100)


def _comprovantes(docs: list[DocumentoSeparado], tipo: str) -> list[tuple[int, set[int]]]:
    """(página, valores em centavos) de cada documento do tipo."""
    saida = []
    for doc in docs:
        if doc.tipo == tipo:
            valores = {_centavos(v.ler_valor(a or b)) for a, b in RE_DINHEIRO.findall(doc.texto)} - {0}
            if valores:
                saida.append((doc.paginas[0].numero, valores))
    return saida


def _soma_itens(nota: Nota) -> int:
    return sum(_centavos(v.ler_valor(p.valor.valor)) for p in nota.produtos)


def _confirmar(nota: Nota, total: int, motivo: str) -> None:
    """O total da nota está confirmado por fora: os itens só valem se somarem esse total."""
    if _soma_itens(nota) != total:
        for p in nota.produtos:
            if p.valor.valor:
                p.valor.situacao = Situacao.REVISAR
                p.valor.motivo = f"{motivo}, mas os itens lidos não somam {_reais(total)}"
        return
    for p in nota.produtos:
        if not p.valor.valor:
            continue
        p.valor.situacao, p.valor.motivo = Situacao.CONFERIDO, motivo
        for campo in (p.quantidade, p.unidade):
            if campo.valor and campo.motivo == SOMA_NAO_FECHA:
                campo.situacao, campo.motivo = Situacao.CONFERIDO, None


def cruzar(notas: list[Nota], docs: list[DocumentoSeparado]) -> list[str]:
    """Ajusta a situação dos produtos e devolve os avisos."""
    depositos = _comprovantes(docs, "comprovante_gastos")
    bloqueios = _comprovantes(docs, "sisbajud")
    if not notas or not (depositos or bloqueios):
        return []
    pendentes = list(notas)
    usados: set[int] = set()  # páginas dos depósitos já ligados a uma nota

    for fontes, nome in ((depositos, "comprovante de depósito"), (bloqueios, "SISBAJUD")):
        livres = list(fontes)

        def ligar(grupo: list[Nota], totais: list[int]) -> bool:
            for i, (pagina, valores) in enumerate(livres):
                if sum(totais) in valores:
                    junto = " (somando duas notas)" if len(grupo) > 1 else ""
                    for nota, total in zip(grupo, totais):
                        _confirmar(nota, total, f"Mesmo valor no {nome}, pág. {pagina}{junto}")
                        pendentes.remove(nota)
                    usados.add(pagina)
                    del livres[i]
                    return True
            return False

        # primeiro o total impresso na nota; se não foi lido (ou não achou par), a soma dos itens
        for nota in list(pendentes):
            for total in dict.fromkeys((_centavos(nota.total), _soma_itens(nota))):
                if total and ligar([nota], [total]):
                    break
        for a, b in combinations(list(pendentes), 2):  # um depósito pagando duas notas
            if a in pendentes and b in pendentes:
                totais = [_centavos(n.total) or _soma_itens(n) for n in (a, b)]
                if all(totais):
                    ligar([a, b], totais)

    avisos = []
    for nota in pendentes:
        total = _centavos(nota.total) or _soma_itens(nota)
        if not total:
            continue
        motivo = f"Nota de {_reais(total)} (pág. {nota.pagina}) sem depósito nem SISBAJUD de mesmo valor"
        avisos.append(motivo)
        for p in nota.produtos:
            if p.valor.valor:
                p.valor.situacao, p.valor.motivo = Situacao.REVISAR, motivo
    for pagina, valores in depositos:
        if pagina not in usados:
            quanto = f" de {_reais(next(iter(valores)))}" if len(valores) == 1 else ""
            avisos.append(f"Depósito{quanto} (pág. {pagina}) sem nota fiscal de mesmo valor")
    return avisos
