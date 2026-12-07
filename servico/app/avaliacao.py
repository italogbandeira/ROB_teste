"""Marcações de certo/errado feitas no painel e o placar delas.

Só entram nomes de campo, tipos de documento e motivos de uma lista fechada: nenhum valor do
processo e nenhum texto livre, para o placar poder ser guardado e compartilhado.
O modelo não aprende com isto; serve para saber onde melhorar as regras.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Literal

from pydantic import BaseModel, Field

from .classificador import CHECKLIST

CAMPOS = (r"^(cpf_autor|nome_autor|numero_sei|numero_processo_judicial|requerido|data_envio_sei_pge|"
          r"tipo_constricao|cid|crm|soma_valor_despendido|secretaria|produto_faltando|"
          r"produto\d{1,3}\.(produto|quantidade|unidade|valor|data_custeio|rename))$")
DOCUMENTOS = {*CHECKLIST, "outro", "carimbo_sei"}
MOTIVOS = {"valor_errado": "valor errado", "documento_errado": "documento errado",
           "nao_achou": "está no processo e não achou", "faltou_item": "faltou produto"}


class Avaliacao(BaseModel):
    campo: str = Field(pattern=CAMPOS)
    situacao: Literal["conferido", "revisar", "vazio"]
    documento: str | None = Field(None, max_length=40)
    veredito: Literal["certo", "errado"] | None
    motivo: Literal["valor_errado", "documento_errado", "nao_achou", "faltou_item"] | None = None


def placar(linhas: list[tuple[str, str, str | None, str, str | None]]) -> dict:
    """Totais e, por campo (os produtos somados), onde está errando."""
    total = Counter()
    por_campo: dict[str, Counter] = defaultdict(Counter)
    detalhes: dict[str, Counter] = defaultdict(Counter)
    for campo, situacao, documento, veredito, motivo in linhas:
        nome = re.sub(r"^produto\d+\.", "produto.", campo)
        total[veredito] += 1
        por_campo[nome][veredito] += 1
        if situacao == "conferido":  # o mais grave: dito como certo e estava errado
            total["conferidos"] += 1
            total["conferidos_errados"] += veredito == "errado"
        if veredito == "errado":
            onde = f" ({documento})" if documento else ""
            detalhes[nome][MOTIVOS.get(motivo, "errado") + onde] += 1
    return {
        "certos": total["certo"], "errados": total["errado"],
        "conferidos": total["conferidos"], "conferidos_errados": total["conferidos_errados"],
        "campos": [{"campo": n, "certos": c["certo"], "errados": c["errado"], "detalhes": dict(detalhes[n])}
                   for n, c in sorted(por_campo.items(), key=lambda x: (-x[1]["errado"], x[0]))],
    }
