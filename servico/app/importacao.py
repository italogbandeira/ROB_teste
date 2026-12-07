"""Compra por importação direta: orçamento em reais e fatura (commercial invoice) em dólar.

O que está em dólar nunca entra na soma em reais nem é convertido. O orçamento não é gasto.
O programa só aponta o que precisa ser conferido.
"""
from __future__ import annotations

import re
import unicodedata

from .classificador import DocumentoSeparado
from .cruzamento import RE_DINHEIRO
from .modelos import Produto

RE_EM_DOLAR = re.compile(r"\d[.,]\d{2}\s*(?:USD\b|US\s?\$)|(?:\bUSD|\bUS\s?\$)\s*\d", re.I)
RE_EM_REAL = re.compile(r"R\s?\$\s*\d")
RE_DATA_FATURA = re.compile(r"\bDATE\s*:?\s*(\d{2})[./](\d{2})[./](\d{4})", re.I)
RE_FRETE = re.compile(r"shipment|shipping|freight", re.I)
RE_TOTAL_ORCAMENTO = re.compile(r"\bTOTAL\s*:?\s*R\$\s*(\d[\d.]*,\d{2})", re.I)
# palavras que não identificam o remédio
GENERICAS = {"solucao", "injetavel", "ampola", "frasco", "capsula", "comprimido", "caixa", "meses"}


def fatura_em_dolar(texto: str) -> bool:
    """Valores escritos em dólar e nenhum em real."""
    return bool(RE_EM_DOLAR.search(texto)) and not RE_EM_REAL.search(texto)


def data_da_fatura(texto: str) -> str | None:
    m = RE_DATA_FATURA.search(texto)
    return "/".join(m.groups()) if m else None


def tem_frete(texto: str) -> bool:
    return bool(RE_FRETE.search(texto))


def _palavras(nome: str) -> set[str]:
    sem_acento = unicodedata.normalize("NFKD", nome.lower()).encode("ascii", "ignore").decode()
    return {p for p in re.findall(r"[a-z]{5,}", sem_acento) if p not in GENERICAS}


def _quantidade(valor) -> float | None:
    try:
        return float(str(valor).replace(",", "."))
    except (TypeError, ValueError):
        return None


def comparar(orcados: list[dict], comprados: list[Produto], pagina: int) -> list[str]:
    """Mesmo remédio no orçamento e na fatura com quantidade diferente."""
    avisos = []
    for item in orcados:
        nome, orcada = item.get("produto") or "", _quantidade(item.get("quantidade"))
        iguais = [p for p in comprados if _palavras(nome) & _palavras(p.produto.valor or "")]
        faturadas = [_quantidade(p.quantidade.valor) for p in iguais]
        if not iguais or orcada is None or None in faturadas or abs(sum(faturadas) - orcada) < 0.001:
            continue
        avisos.append(f"Quantidade diferente: o orçamento (pág. {pagina}) traz {orcada:g} e a fatura em dólar, "
                      f"{sum(faturadas):g}, de {iguais[0].produto.valor}. Confira se há outra fatura ou entrega parcial.")
    return avisos


def total_do_orcamento(doc: DocumentoSeparado) -> str | None:
    m = RE_TOTAL_ORCAMENTO.search(doc.texto)
    return f"R$ {m.group(1)}" if m else None


def valores_em_reais(docs: list[DocumentoSeparado], limite: int = 5) -> list[str]:
    """Onde pode estar o que foi pago: contrato de câmbio, comprovantes e SISBAJUD."""
    achados: dict[str, int] = {}
    for doc in docs:
        if doc.tipo in {"orcamento", "nota_fiscal"}:
            continue
        for p in doc.paginas:
            texto = p.texto.lower()
            if doc.tipo not in {"sisbajud", "comprovante_gastos"} and not re.search(r"c[aâ]mbio|comprovante|alvar[aá]", texto):
                continue
            for m in RE_DINHEIRO.finditer(p.texto):
                achados.setdefault(f"R$ {m.group(1) or m.group(2)}", p.numero)
    return [f"{valor} (pág. {pagina})" for valor, pagina in list(achados.items())[:limite]]
