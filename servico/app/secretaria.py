"""Secretaria do Ministério da Saúde que recebe o pedido (POP 3.3.1, art. 10 da Portaria 6.212/2024).

Regra fixa: medicamento oncológico ou oftalmológico vai para a SAES; todo o resto, para a SECTICS.
O que NÃO é fixo é saber a categoria: o agente usa o CID e, como pista, o código ATC do medicamento
na RENAME. O resultado é sempre uma sugestão ("revisar"): a classificação é de quem analisa.
"""
from __future__ import annotations

from .modelos import Campo, Situacao

SAES = "SAES (Secretaria de Atenção Especializada à Saúde)"
SECTICS = ("SECTICS (Secretaria de Ciência, Tecnologia, Inovação e do Complexo "
           "Econômico-Industrial da Saúde)")
POR_CATEGORIA = {"oncológico": SAES, "oftalmológico": SAES, "outro": SECTICS}


def categoria_do_cid(cid: str) -> str:
    """CID-10: C00 a D48 são neoplasias; H00 a H59, doenças do olho."""
    letra, numero = cid[:1].upper(), int(cid[1:3])
    if letra == "C" or (letra == "D" and numero <= 48):
        return "oncológico"
    if letra == "H" and numero <= 59:
        return "oftalmológico"
    return "outro"


def sugerir(cid: Campo, pelo_atc: set[str] = frozenset()) -> Campo:
    """`pelo_atc`: categorias dos medicamentos encontrados na RENAME."""
    destinos = {POR_CATEGORIA[c] for c in pelo_atc}
    categorias = ", ".join(sorted(pelo_atc))
    if not cid.valor:
        if len(destinos) == 1:
            return Campo(valor=destinos.pop(), situacao=Situacao.REVISAR,
                         motivo=f"Sugestão só pelo código ATC na RENAME ({categorias}), sem CID: confirmar")
        # sem CID não se presume "o resto": fica em branco
        return Campo(motivo="Sem CID: classificar o medicamento para saber a secretaria")
    categoria = categoria_do_cid(cid.valor)
    motivo = f"Sugestão pelo CID {cid.valor} ({categoria}): confirmar a classificação do medicamento"
    if cid.situacao != Situacao.CONFERIDO and cid.motivo:
        motivo += f". Atenção ao CID: {cid.motivo}"
    if destinos == {POR_CATEGORIA[categoria]}:
        motivo += ". O código ATC na RENAME leva à mesma secretaria"
    elif destinos:
        motivo += f". ATENÇÃO: pelo código ATC na RENAME há medicamento {categorias}"
    return Campo(valor=POR_CATEGORIA[categoria], situacao=Situacao.REVISAR, origem=cid.origem, motivo=motivo)
