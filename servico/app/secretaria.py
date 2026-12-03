"""Secretaria do Ministério da Saúde que recebe o pedido (POP 3.3.1, art. 10 da Portaria 6.212/2024).

Regra fixa: medicamento oncológico ou oftalmológico vai para a SAES; todo o resto, para a SECTICS.
O que NÃO é fixo é saber a categoria: o agente só tem o CID, então o resultado é sempre uma
sugestão ("revisar"). A classificação do medicamento é de quem analisa.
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


def sugerir(cid: Campo) -> Campo:
    if not cid.valor:
        # sem CID não se presume "o resto": fica em branco
        return Campo(motivo="Sem CID: classificar o medicamento para saber a secretaria")
    categoria = categoria_do_cid(cid.valor)
    motivo = f"Sugestão pelo CID {cid.valor} ({categoria}): confirmar a classificação do medicamento"
    if cid.situacao != Situacao.CONFERIDO and cid.motivo:
        motivo += f". Atenção ao CID: {cid.motivo}"
    return Campo(valor=POR_CATEGORIA[categoria], situacao=Situacao.REVISAR, origem=cid.origem, motivo=motivo)
