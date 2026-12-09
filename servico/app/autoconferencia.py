"""Conferências de coerência feitas pelo próprio programa depois da leitura (sem modelo, sem RAM extra).

Cada falha vira aviso curto, sem valor do processo, que entra no resultado e na ficha do campo.
"""
from __future__ import annotations

from . import cid as tabela_cid
from . import validadores as v
from .modelos import Resultado, Situacao

TRIBUNAIS_DE_PE = {"405": "TRF5", "817": "TJPE"}


def conferir(r: Resultado) -> dict[str, list[str]]:
    """{campo: [o que não bateu]}. Pode rebaixar um campo "conferido" para "revisar"."""
    achados: dict[str, list[str]] = {}

    def falha(campo: str, texto: str) -> None:
        achados.setdefault(campo, []).append(texto)

    cnj = r.triagem.numero_processo_judicial
    d = v.digitos(cnj.valor or "")
    if len(d) == 20 and d[13:16] not in TRIBUNAIS_DE_PE:
        codigo = f"{d[13]}.{d[14:16]}"
        falha("numero_processo_judicial", f"número de tribunal de fora de Pernambuco (código {codigo})")
        if cnj.situacao == Situacao.CONFERIDO:
            cnj.situacao = Situacao.REVISAR
            cnj.motivo = f"Número de tribunal de fora de Pernambuco (código {codigo}): confira se é o da ação, não de um recurso"
        r.avisos.append(f"Nº do processo judicial é de tribunal fora de Pernambuco (código {codigo}): confira.")

    cid = r.farmaceutico.cid
    if cid.valor and tabela_cid.descricao(cid.valor) is None and v.cid_valido(cid.valor):
        falha("cid", "código com formato certo, mas que não existe na tabela CID-10")

    crm = r.farmaceutico.crm
    if crm.valor and " - " not in crm.valor:
        falha("crm", "CRM sem o nome do médico")

    for i, produto in enumerate(r.farmaceutico.produtos, start=1):
        rotulo = f"produto{i}"
        valor = produto.valor.valor or ""
        if produto.produto.valor and not valor:
            falha(f"{rotulo}.valor", "produto sem valor")
        if produto.produto.valor and not produto.quantidade.valor:
            falha(f"{rotulo}.quantidade", "produto sem quantidade")
        if valor and not valor.startswith("US$") and v.ler_data(produto.data_custeio.valor or "") is None:
            falha(f"{rotulo}.data_custeio", "valor sem data de custeio: o item fica fora da soma por ano")
            r.avisos.append(f"Produto {i} tem valor mas não tem data de custeio válida: fica fora da soma por ano.")
    return achados
